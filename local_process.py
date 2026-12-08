"""One offline inference process per caption worker, with bounded reply waits."""
import atexit
import json
import queue
import subprocess
import threading


class LocalProcess:
    def start(self, command, env, label, timeout=90):
        self.label = label
        self.proc = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", env=env, creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        self.replies = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        try:
            if not self._reply(timeout).get("ready"):
                raise RuntimeError(f"{self.label} 초기화할 수 없습니다.")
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
            raise RuntimeError(f"{self.label} 응답 시간이 초과되었습니다. 자막을 다시 시작하세요.") from exc
        if not isinstance(data, dict) or "error" in data:
            detail = data.get("error", "") if isinstance(data, dict) else ""
            raise RuntimeError(f"{self.label} 종료. 모델 파일을 확인하고 다시 시작하세요. " + detail)
        return data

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
