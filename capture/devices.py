"""장치를 정확한 이름/호스트 API로 복원하고 오디오에는 숫자 ID만 전달한다."""


import re


def restored_input(options, label, previous=None):
    if not isinstance(label, str):
        return ""
    if label in options:
        return label
    # Older versions stored the rendered label, including the temporary PortAudio index.
    def name_only(value):
        return re.sub(r"^(스피커 소리 · )?\[\d+\] ", r"\1", value, count=1)
    if isinstance(previous, dict):
        matches = [key for key, ref in options.items() if ref and all(
            previous.get(field) == ref.get(field) for field in ("backend", "hostapi", "name"))]
    else:
        matches = [key for key in options if name_only(key) == name_only(label)]
    return matches[0] if len(matches) == 1 else ""


class DeviceSelectionError(ValueError):
    pass


DEFAULT_LABELS = {"input": "Windows 기본 입력", "output": "Windows 기본 출력"}


class DeviceCatalog:
    def __init__(self, devices, hostapis):
        self.devices = []
        for position, info in enumerate(devices):
            self.devices.append({"index": int(info.get("index", position)), "name": info["name"],
                                 "hostapi": hostapis[info["hostapi"]]["name"],
                                 "max_input_channels": info["max_input_channels"],
                                 "max_output_channels": info["max_output_channels"]})

    def available(self, kind):
        if kind not in DEFAULT_LABELS:
            raise ValueError("장치 종류는 input 또는 output이어야 합니다.")
        return [device for device in self.devices if device[f"max_{kind}_channels"] > 0]

    @staticmethod
    def reference(device):
        return {key: device[key] for key in ("index", "name", "hostapi")}

    @staticmethod
    def device_label(device):
        return f"[{device['index']}] {device['name']}, {device['hostapi']}"

    def options(self, kind):
        result = {DEFAULT_LABELS[kind]: None}
        # 같은 장치를 여러 API로 열 수 있다. 공유 출력용 WASAPI를 먼저 보여 준다.
        priority = {"Windows WASAPI": 0, "MME": 1, "Windows DirectSound": 2, "Windows WDM-KS": 3}
        devices = sorted(self.available(kind), key=lambda device: priority.get(device["hostapi"], 4))
        result.update({self.device_label(device): self.reference(device) for device in devices})
        return result

    def wasapi_output(self, saved):
        """명시적으로 선택한 출력과 이름이 정확히 같은 WASAPI 항목만 제안한다."""
        source = self.resolve(saved, "output")
        if source is None:
            raise DeviceSelectionError("TTS 출력에서 실제 장치를 먼저 선택하세요. Windows 기본 출력은 임의로 바꾸지 않습니다.")
        if source["hostapi"] == "Windows WASAPI":
            return source
        matches = [device for device in self.available("output")
                   if device["name"] == source["name"] and device["hostapi"] == "Windows WASAPI"]
        if len(matches) != 1:
            raise DeviceSelectionError("같은 이름의 WASAPI 출력을 하나로 확인할 수 없습니다. "
                                       "TTS 출력 목록에서 원하는 장치의 Windows WASAPI 항목을 직접 선택하세요.")
        return self.reference(matches[0])

    def resolve(self, saved, kind):
        """이전 문자열/숫자 설정도 복원. 이름 부분 일치와 임의 기본 장치 대체는 하지 않는다."""
        devices = self.available(kind)
        if saved is None:
            return None
        preferred_index = None
        if isinstance(saved, dict):
            if not isinstance(saved.get("name"), str) or not isinstance(saved.get("hostapi"), str):
                raise DeviceSelectionError("저장된 장치 정보가 잘못되었습니다. 입력·출력 장치를 다시 선택하세요.")
            matches = [device for device in devices if device["name"] == saved["name"]
                       and device["hostapi"] == saved["hostapi"]]
            if type(saved.get("index")) is int:
                preferred_index = saved["index"]
        elif type(saved) is int or (isinstance(saved, str) and saved.isdecimal()):
            matches = [device for device in devices if device["index"] == int(saved)]
        elif isinstance(saved, str):
            query = saved.strip().casefold()
            matches = [device for device in devices if query in (
                device["name"].casefold(),
                f"{device['name']} {device['hostapi']}".casefold(),
                f"{device['name']}, {device['hostapi']}".casefold())]
        else:
            raise DeviceSelectionError("장치 설정은 기본값, 장치 번호 또는 장치 정보여야 합니다.")
        if len(matches) > 1 and preferred_index is not None:
            preferred = [device for device in matches if device["index"] == preferred_index]
            if len(preferred) == 1:
                matches = preferred
        direction = "입력" if kind == "input" else "출력"
        if not matches:
            raise DeviceSelectionError(f"저장한 {direction} 장치를 찾을 수 없습니다. 장치 목록에서 다시 선택하고 저장하세요.")
        if len(matches) != 1:
            raise DeviceSelectionError(f"동일한 이름의 {direction} 장치가 여러 개입니다. [번호]로 구분해 다시 선택하세요.")
        return self.reference(matches[0])

    def label(self, saved, kind):
        reference = self.resolve(saved, kind)
        return DEFAULT_LABELS[kind] if reference is None else self.device_label(reference)


def resolve_device_index(backend, selection, kind):
    """실제 장치 열기 직전에 복원한다. PortAudio의 문자열 부분 검색을 사용하지 않는다."""
    catalog = DeviceCatalog(backend.query_devices(), backend.query_hostapis())
    if selection is None:
        # 기본 장치도 현재 숫자 ID로 고정해 조회와 스트림 생성에 동일한 ID를 쓴다.
        selection = int(backend.query_devices(kind=kind)["index"])
    return catalog.resolve(selection, kind)["index"]


def playback_error_message(reference, error):
    label = DeviceCatalog.device_label(reference)
    if reference["hostapi"] == "Windows WDM-KS":
        advice = ("TTS 출력에서 같은 장치의 Windows WASAPI 항목을 선택하고 ‘설정 저장·장치 적용’을 누르세요. "
                  "‘같은 장치 WASAPI’ 버튼으로 찾을 수 있습니다.")
    else:
        advice = ("선택한 장치의 연결·음소거와 Voicemeeter 사용 시 엔진 실행을 확인하세요. "
                  "헤드셋의 Windows WASAPI 또는 MME 출력에서 F5로 먼저 확인하세요.")
    return f"출력을 열 수 없습니다: {label}. {advice}\n원인: {error}"
