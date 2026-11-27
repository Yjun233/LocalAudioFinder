from typing import Any, Dict, List, Optional

import numpy as np
import pyaudio

from dejavu.base_classes.base_recognizer import BaseRecognizer
from dejavu.config.settings import get_logger

logger = get_logger(__name__)


class MicrophoneRecognizer(BaseRecognizer):
    default_chunksize: int = 8192
    default_format: int = pyaudio.paInt16
    default_channels: int = 2
    default_samplerate: int = 44100

    def __init__(self, dejavu: "Dejavu") -> None:
        super().__init__(dejavu)
        self.audio: pyaudio.PyAudio = pyaudio.PyAudio()
        self.stream: Optional[pyaudio.Stream] = None
        self.data: List[List[int]] = []
        self.channels: int = MicrophoneRecognizer.default_channels
        self.chunksize: int = MicrophoneRecognizer.default_chunksize
        self.samplerate: int = MicrophoneRecognizer.default_samplerate
        self.recorded: bool = False

    def __del__(self) -> None:
        """Clean up PyAudio resources."""
        if self.stream is not None:
            self.stream.stop_stream()
            self.stream.close()
        self.audio.terminate()

    def start_recording(self, channels: int = default_channels,
                        samplerate: int = default_samplerate,
                        chunksize: int = default_chunksize) -> None:
        logger.info("Starting recording")
        self.chunksize = chunksize
        self.channels = channels
        self.recorded = False
        self.samplerate = samplerate

        if self.stream:
            self.stream.stop_stream()
            self.stream.close()

        self.stream = self.audio.open(
            format=self.default_format,
            channels=channels,
            rate=samplerate,
            input=True,
            frames_per_buffer=chunksize,
        )

        self.data = [[] for i in range(channels)]

    def process_recording(self) -> None:
        logger.debug("Processing recording chunk")
        data = self.stream.read(self.chunksize)
        nums = np.frombuffer(data, np.int16)
        for c in range(self.channels):
            self.data[c].extend(nums[c::self.channels])

    def stop_recording(self) -> None:
        logger.info("Recording complete")
        self.stream.stop_stream()
        self.stream.close()
        self.stream = None
        self.recorded = True

    def recognize_recording(self) -> Dict[str, Any]:
        if not self.recorded:
            raise NoRecordingError("Recording was not complete/begun")
        return self._recognize(*self.data)

    def get_recorded_time(self) -> float:
        return len(self.data[0]) / self.samplerate

    def recognize(self, seconds: int = 10) -> Dict[str, Any]:
        self.start_recording()
        for i in range(0, int(self.samplerate / self.chunksize * int(seconds))):
            self.process_recording()
        self.stop_recording()
        return self.recognize_recording()


class NoRecordingError(Exception):
    pass
