import asyncio
import sys
import time
from types import SimpleNamespace

from myjarvis.jarvis_desktop.telemetry_hub import TelemetryHub


def test_gpu_metrics_use_nvml_on_each_sample(monkeypatch):
    class NvmlError(Exception):
        pass

    calls = []
    memory = SimpleNamespace(used=3 * 1024**2, total=12 * 1024**2, free=9 * 1024**2)
    nvml = SimpleNamespace(
        NVMLError=NvmlError,
        NVML_TEMPERATURE_GPU=0,
        nvmlInit=lambda: None,
        nvmlDeviceGetHandleByIndex=lambda index: index,
        nvmlDeviceGetName=lambda handle: "GPU",
        nvmlDeviceGetUtilizationRates=lambda handle: (
            calls.append(handle) or SimpleNamespace(gpu=len(calls) * 10)
        ),
        nvmlDeviceGetTemperature=lambda handle, kind: 42,
        nvmlDeviceGetMemoryInfo=lambda handle: memory,
    )
    monkeypatch.setitem(sys.modules, "pynvml", nvml)
    hub = TelemetryHub({"app": {}})

    first = hub.query_gpu()
    second = hub.query_gpu()

    assert first["gpu"] == 10
    assert second["gpu"] == 20
    assert second["vram_used_mib"] == 3
    assert second["vram_total_mib"] == 12


def test_nvml_failure_uses_rate_limited_fallback(monkeypatch):
    class NvmlError(Exception):
        pass

    def fail():
        raise NvmlError("unavailable")

    nvml = SimpleNamespace(NVMLError=NvmlError, nvmlInit=fail)
    monkeypatch.setitem(sys.modules, "pynvml", nvml)
    calls = []

    def check_output(*args, **kwargs):
        calls.append(1)
        return "GPU, 50, 42, 3, 12, 9"

    monkeypatch.setattr("subprocess.check_output", check_output)
    hub = TelemetryHub({"app": {}})
    assert hub.query_gpu()["gpu"] == 50
    assert hub.query_gpu()["gpu"] == 50
    assert len(calls) == 1


def test_sse_metrics_continue_at_200ms_during_other_events(tmp_path, monkeypatch):
    import myjarvis.jarvis_desktop as desktop
    from myjarvis.jarvis_desktop import config, memory_store, outcomes

    monkeypatch.setattr(config, "load_config", lambda: {"app": {}})
    monkeypatch.setattr(memory_store, "DEFAULT_DB_PATH", tmp_path / "memory.db")
    monkeypatch.setattr(outcomes, "DEFAULT_JOURNAL_DIR", tmp_path / "journal")
    previously_loaded = "myjarvis.jarvis_desktop.router" in sys.modules
    from myjarvis.jarvis_desktop import router

    monkeypatch.setattr(router, "_ensure_background_tasks", lambda: None)
    monkeypatch.setattr(router._TTS, "status", lambda: {})
    monkeypatch.setattr(router._WEB_BRIDGE, "status", lambda: {})
    monkeypatch.setattr(router._TELEMETRY, "read_agents", lambda: {})

    async def metrics():
        return {"cpu": 1}

    monkeypatch.setattr(router, "_collect_metrics", metrics)

    async def run():
        request = SimpleNamespace(
            is_disconnected=lambda: asyncio.sleep(0, result=False)
        )
        response = await router.sse_events(request)
        stream = response.body_iterator
        try:
            for _ in range(4):
                await anext(stream)
            started = time.monotonic()
            while time.monotonic() - started < 0.7:
                router._SSE_QUEUES[-1].put_nowait(("test", {}))
                event = await anext(stream)
                if event.startswith("event: metrics"):
                    return time.monotonic() - started
                await asyncio.sleep(0.01)
            raise AssertionError("metrics stopped while other events arrived")
        finally:
            await stream.aclose()

    try:
        elapsed = asyncio.run(run())
        assert 0.15 <= elapsed < 0.65
    finally:
        if not previously_loaded:
            router._MEMORY._conn.close()
            sys.modules.pop("myjarvis.jarvis_desktop.router", None)
            if getattr(desktop, "router", None) is router:
                del desktop.router
