import pytest
from tools.video.transcribe import FasterWhisperTranscriber


class FakeSeg:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self):
        self.calls = 0
    def transcribe(self, path):
        self.calls += 1
        return ([FakeSeg(" hello"), FakeSeg("world ")], {"language": "en"})


@pytest.mark.asyncio
async def test_transcriber_joins_segments_and_loads_once():
    model = FakeModel()
    loads = {"n": 0}
    def loader():
        loads["n"] += 1
        return model
    tr = FasterWhisperTranscriber(model_size="base", concurrency=1, model_loader=loader)
    assert await tr.transcribe("/tmp/a.mp4") == "hello world"
    assert await tr.transcribe("/tmp/b.mp4") == "hello world"
    assert loads["n"] == 1          # модель грузится один раз
    assert model.calls == 2
