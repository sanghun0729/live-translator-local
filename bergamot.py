"""Persistent offline Bergamot worker using a project-local Windows Node runtime."""
import atexit
import hashlib
import json
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import zipfile
from pathlib import Path

from models import CATALOG, ROOT, model_dir, needed


def node_executable():
    folder = model_dir("bergamot-node")
    entry = CATALOG["bergamot-node"]["executable"]
    target = folder / "node.exe"

    def valid(path):
        if not path.is_file() or path.stat().st_size != entry["bytes"]:
            return False
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == entry["digest"]

    if valid(target):
        return target
    if shutil.disk_usage(folder).free < entry["bytes"]:
        raise OSError("모델 폴더에 경량 번역 실행 파일을 풀 공간이 필요합니다 (약 92 MB).")
    with zipfile.ZipFile(folder / "node.zip") as archive:
        member = archive.getinfo(entry["member"])
        if member.file_size != entry["bytes"]:
            raise ValueError("Node 압축 파일을 확인할 수 없습니다. 모델 관리에서 다시 설치하세요.")
        fd, name = tempfile.mkstemp(dir=folder)
        tmp = Path(name)
        try:
            with os.fdopen(fd, "wb") as out, archive.open(member) as src:
                shutil.copyfileobj(src, out)
            if not valid(tmp):
                raise ValueError("경량 번역 실행 파일 검증 실패. 모델 관리에서 다시 설치하세요.")
            try:
                os.replace(tmp, target)
            except PermissionError:
                if not valid(target):
                    raise
        finally:
            tmp.unlink(missing_ok=True)
    return target


class Bergamot:
    def __init__(self):
        for key in ("bergamot-wasm", "bergamot-en-ko"):
            if needed(key, verify=True):
                raise ValueError("경량 번역 파일 검증 실패. 모델 관리에서 선택 다운로드를 다시 실행하세요.")
        env = dict(os.environ)
        env.pop("NODE_OPTIONS", None)
        env.pop("NODE_PATH", None)
        self.proc = subprocess.Popen(
            [str(node_executable()), str(ROOT / "assets/bergamot.cjs"),
             str(model_dir("bergamot-wasm")), str(model_dir("bergamot-en-ko"))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", env=env, creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        self.replies = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        try:
            if not self._reply(90).get("ready"):
                raise RuntimeError("경량 번역기를 초기화할 수 없습니다.")
        except BaseException:
            self.close()
            raise
        atexit.register(self.close)

    def _read(self):
        try:
            with self.proc.stdout as stream:
                for line in stream:
                    self.replies.put(json.loads(line))
        finally:
            self.replies.put(None)

    def _reply(self, timeout):
        try:
            data = self.replies.get(timeout=timeout)
        except queue.Empty as exc:
            self.close()
            raise RuntimeError("경량 번역기 응답 시간이 초과되었습니다. 자막을 다시 시작하세요.") from exc
        if not isinstance(data, dict) or "error" in data:
            detail = data.get("error", "") if isinstance(data, dict) else ""
            raise RuntimeError("경량 번역기가 종료되었습니다. 모델 파일을 확인하고 다시 시작하세요. " + detail)
        return data

    def translate(self, texts):
        try:
            self.proc.stdin.write(json.dumps(texts, ensure_ascii=True) + "\n")
            self.proc.stdin.flush()
        except OSError as exc:
            raise RuntimeError("경량 번역기 연결이 종료되었습니다. 자막을 다시 시작하세요.") from exc
        lines = self._reply(45).get("translations")
        if not isinstance(lines, list) or len(lines) != len(texts) or not all(isinstance(s, str) for s in lines):
            raise RuntimeError("경량 번역 결과를 읽을 수 없습니다.")
        return [line or None for line in lines]

    def close(self):
        atexit.unregister(self.close)
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
