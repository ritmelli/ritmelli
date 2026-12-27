import pytest

from ritmelli.kernel import Event
from ritmelli.kernel.effect import executors
from ritmelli.ports.analysis import effects as analysis
from ritmelli.ports.clock import effects as clock
from ritmelli.ports.http import effects as http
from ritmelli.ports.invite import effects as invite
from ritmelli.ports.reports import effects as reports
from ritmelli.ports.secret import effects as secret
from ritmelli.ports.session import effects as session
from ritmelli.ports.sound_device import effects as sound_device
from ritmelli.ports.voice_changer import effects as voice_changer
from ritmelli.ports.win_volume import effects as win_volume
from ritmelli.ports.window import effects as window

RAIL_OF = {
    analysis.AnalyzeTrack: "general",
    analysis.StopAnalysis: "general",
    clock.Wait: "general",
    http.Get: "general",
    http.Post: "general",
    invite.FindInvite: "general",
    reports.FreezeReport: "general",
    reports.KeepReport: "general",
    reports.ReadReports: "general",
    secret.Draw: "general",
    session.CloseSession: "general",
    session.OpenSession: "general",
    session.SetSessionVoice: "general",
    sound_device.CheckDevices: "devices",
    sound_device.OpenDevices: "devices",
    sound_device.RunMicSetup: "devices",
    voice_changer.StartVoiceChanger: "general",
    voice_changer.StopVoiceChanger: "general",
    win_volume.SetMicVolume: "devices",
    window.RaiseWindow: "general",
    window.CloseWindow: "general",
    window.MinimizeWindow: "general",
    window.MaximizeWindow: "general",
}
FEATURE_OF = {
    analysis.TrackAnalyzed: None,
    analysis.AnalysisFailed: None,
    clock.Waited: None,
    http.Got: None,
    http.GetFailed: None,
    http.Posted: None,
    http.PostFailed: None,
    invite.InviteFound: None,
    invite.InviteRefused: None,
    invite.InviteUnreached: None,
    reports.ReportFrozen: None,
    reports.ReportKept: None,
    reports.ReportRefused: None,
    reports.ReportsRead: None,
    secret.Drawn: None,
    session.SessionEnded: "session",
    session.SessionLinked: "session",
    session.SessionLost: "session",
    session.SessionVoiceChanged: "session",
    sound_device.DevicesChecked: None,
    sound_device.DevicesOpened: None,
    sound_device.DevicesFailed: None,
    sound_device.DevicesOpenedAtStart: "devices",
    sound_device.DevicesNotOpened: "devices",
    sound_device.DeviceListChanged: "devices",
    sound_device.MicChecked: "devices",
    sound_device.MicSetupEnded: None,
    voice_changer.VoiceChangerListening: "voice",
    voice_changer.VoiceChangerMeasured: "voice",
    voice_changer.VoiceChangerFailed: "voice",
    win_volume.MicVolumeRead: "voice",
    window.WindowRaised: None,
    window.WindowMissing: None,
    window.WindowResized: "window",
    window.WindowShown: "window",
}


@pytest.mark.parametrize("mode", ["mock", "run"])
def test_each_mode_runs_each_effect_of_the_ports_on_its_rail(mode: str) -> None:
    found = executors(mode, ("ritmelli.ports",))
    assert {effect: each.rail for effect, each in found.items()} == RAIL_OF


def test_each_event_of_the_ports_belongs_to_its_feature() -> None:
    events = Event.__subclasses__()
    ours = [each for each in events if each.__module__.startswith("ritmelli.ports.")]
    assert {event: event.feature for event in ours} == FEATURE_OF
