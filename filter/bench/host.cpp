static const CLSID CLSID_FakeVendor = {0x6b0c1f2e, 0x3d4a, 0x4b5c, {0x8d, 0x9e, 0x0f, 0x1a, 0x2b, 0x3c, 0x4d, 0x5e}};
static const CRegAPOProperties<1> g_vendor_registration(CLSID_FakeVendor, L"Fake vendor", L"", 1, 0,
                                                        __uuidof(IAudioProcessingObject));
static LONG g_vendors = 0;
static bool g_fail_registration = false;
extern "C" __declspec(dllexport) void bench_fail_registration() { g_fail_registration = true; }

// The fake vendor zeros quiet samples. The Windows base class checks the format and refuses a second lock.
class FakeVendor : public CBaseAudioProcessingObject, public IApoAcousticEchoCancellation {
    ULONG m_references = 1;
public:
    FakeVendor() : CBaseAudioProcessingObject(g_vendor_registration) { g_vendors++; }
    virtual ~FakeVendor() { g_vendors--; }

    STDMETHODIMP QueryInterface(REFIID asked, void** given) override {
        if (asked == __uuidof(IUnknown) || asked == __uuidof(IAudioProcessingObject)) {
            *given = static_cast<IAudioProcessingObject*>(this);
        } else if (asked == __uuidof(IAudioProcessingObjectRT)) {
            *given = static_cast<IAudioProcessingObjectRT*>(this);
        } else if (asked == __uuidof(IAudioProcessingObjectConfiguration)) {
            *given = static_cast<IAudioProcessingObjectConfiguration*>(this);
        } else if (asked == __uuidof(IApoAcousticEchoCancellation)) {
            *given = static_cast<IApoAcousticEchoCancellation*>(this);
        } else {
            *given = nullptr;
            return E_NOINTERFACE;
        }
        AddRef();
        return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++m_references; }
    STDMETHODIMP_(ULONG) Release() override {
        const ULONG left = --m_references;
        if (!left) {
            delete this;
        }
        return left;
    }

    STDMETHODIMP GetRegistrationProperties(APO_REG_PROPERTIES** out) override {
        return std::exchange(g_fail_registration, false) ? E_OUTOFMEMORY
                                                        : CBaseAudioProcessingObject::GetRegistrationProperties(out);
    }
    STDMETHODIMP Initialize(UINT32 size, BYTE* start) override {
        const auto* given = reinterpret_cast<const APOInitBaseStruct*>(start);
        if (size != sizeof(APOInitSystemEffects) || !given || given->cbSize != size || given->clsid != CLSID_FakeVendor) {
            return E_INVALIDARG;
        }
        m_bIsInitialized = true;
        return S_OK;
    }

    // A block marked as silence keeps the mark, and samples that are not zero: only the mark counts
    STDMETHODIMP_(void) APOProcess(UINT32, APO_CONNECTION_PROPERTY** ins, UINT32,
                                   APO_CONNECTION_PROPERTY** outs) override {
        const auto* from = reinterpret_cast<const float*>(ins[0]->pBuffer);
        auto* to = reinterpret_cast<float*>(outs[0]->pBuffer);
        for (UINT32 i = 0; i < ins[0]->u32ValidFrameCount * m_u32SamplesPerFrame; i++) {
            to[i] = std::fabs(from[i]) < 0.25f ? 0.0f : from[i];
        }
        outs[0]->u32ValidFrameCount = std::exchange(ins[0]->u32ValidFrameCount, 0u);  // a second run gives none
        outs[0]->u32BufferFlags = ins[0]->u32BufferFlags;
    }
};

static HRESULT MakeVendor(int, CLSID* clsid, IUnknown** vendor) {
    *clsid = CLSID_FakeVendor;
    *vendor = static_cast<IAudioProcessingObject*>(new FakeVendor);
    return S_OK;
}

// A host asks for its vendor only while its class factory makes it. Without the hook, it reads the registry
static HRESULT MakeHost(IAudioProcessingObject** host) {
    g_cria_hospedado = MakeVendor;
    const HRESULT made = g_fabricas_hospede[0].CreateInstance(nullptr, IID_PPV_ARGS(host));
    g_cria_hospedado = nullptr;
    return made;
}
