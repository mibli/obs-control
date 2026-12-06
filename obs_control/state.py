from dataclasses import dataclass

@dataclass(frozen=True)
class State:
    scene: str
    code: str | None
    mic: bool | None
    camera: bool | None
    live: bool
    camera_present: bool = True
    mic_present: bool = True
    mic_unmuted: bool | None = None

    def encode(self):
        if self.code is None or self.mic is None or self.camera is None:
            return None
        return f'{self.code}{int(self.mic)}{int(self.camera)}{int(self.live)}'

