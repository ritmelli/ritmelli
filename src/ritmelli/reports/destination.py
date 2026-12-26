"""The Sentry project that takes the reports of each channel of a build. An address here
is public: it can only send, never read."""

from ritmelli.machine.build import Channel

DSN: dict[Channel, str] = {
    "production": "https://44a4c1749ce862fbfeb8b3153468aeb9@o4512454104907776.ingest.de.sentry.io/4512454111395920",
    "test": "https://49317429280d06ebc2376e25da084bde@o4512454104907776.ingest.de.sentry.io/4512662795518032",
}
