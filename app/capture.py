"""用 PyAudioWPatch 捕获「系统正在播放的声音」（WASAPI 回环）。

不碰 DejaVu 源码：独立把电脑扬声器输出录成 16-bit PCM wav，
再交给 DejaVu 的 FileRecognizer 做文件识别。
"""
import os
import wave


def capture(seconds=12, output_path="capture.wav", device_index=None,
            channels=None, rate=None):
    """捕获系统默认输出设备的回环音频，保存为 16-bit PCM wav。

    :return: (output_path, rate, channels)
    """
    import time
    import pyaudiowpatch as pyaudio

    p = pyaudio.PyAudio()
    stream = None
    frames = []
    try:
        if device_index is None:
            try:
                loopback = p.get_default_wasapi_loopback()
            except Exception:
                try:
                    wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
                    default_out = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
                    loopback = default_out
                    for dev in p.get_loopback_device_info_generator():
                        if default_out["name"] in dev["name"]:
                            loopback = dev
                            break
                except Exception:
                    loopback = None
        else:
            loopback = p.get_device_info_by_index(int(device_index))

        if loopback is None:
            raise RuntimeError(
                "未找到可用的 WASAPI 回环设备（系统音频捕获不可用）。"
                "请确认：①本机使用 WASAPI 音频（Windows 默认）；②扬声器/默认输出设备正常。")

        rate = int(rate or loopback.get("defaultSampleRate") or 44100)
        channels = int(channels or loopback.get("maxInputChannels") or 2)
        if channels <= 0:
            channels = 2

        stream = p.open(
            format=pyaudio.paInt16,
            channels=channels,
            rate=rate,
            input=True,
            input_device_index=int(loopback["index"]),
            frames_per_buffer=4096,
            start=False,
        )
        stream.start_stream()
        time.sleep(0.2)

        chunk = 4096
        start_ts = time.monotonic()
        while time.monotonic() - start_ts < seconds:
            try:
                data = stream.read(chunk, exception_on_overflow=False)
            except Exception as e:
                raise RuntimeError(f"读取音频流失败：{e}")
            if data:
                frames.append(data)
        stream.stop_stream()
        stream.close()
        stream = None
    except Exception:
        if stream is not None:
            try:
                stream.stop_stream()
                stream.close()
            except Exception:
                pass
        raise
    finally:
        p.terminate()

    if not frames:
        raise RuntimeError(
            "未捕获到任何音频数据。请确认：①系统正在播放声音；"
            "②扬声器/默认输出设备可用且未静音；③未使用会独占设备的虚拟声卡。")

    out = os.path.abspath(output_path)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with wave.open(out, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"".join(frames))

    return out, rate, channels
