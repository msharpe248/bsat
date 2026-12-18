"""One GPU per host, one training process under the workspace lock."""
import subprocess
import time


def temperature():
    output = subprocess.check_output([
        "nvidia-smi", "-i", "0", "--query-gpu=temperature.gpu",
        "--format=csv,noheader,nounits"], text=True, timeout=10)
    value = int(output.strip())
    if not 0 < value < 120:
        raise RuntimeError("Invalid GPU temperature")
    return value


class Cooling:
    """Check between bounded batches. Fail closed on missing telemetry."""
    def __init__(self, synchronize):
        self.sync = synchronize
        self.start = self.last = time.monotonic()

    def __enter__(self):
        self.check(force=True)
        return self

    def check(self, force=False):
        now = time.monotonic()
        if not force and now - self.last < 5:
            return
        self.sync()
        temp = temperature()
        print(f"GPU {temp} C, elapsed {now-self.start:.1f}s")
        if temp >= 78 or now - self.start >= 600 or (force and temp > 65):
            self.cool()
        self.last = time.monotonic()

    def cool(self):
        self.sync()
        print("GPU cooling for at least 120s")
        time.sleep(120)
        for _ in range(60):
            temp = temperature()
            print(f"GPU {temp} C after break")
            if temp <= 65:
                self.start = self.last = time.monotonic()
                return
            time.sleep(15)
        raise RuntimeError("GPU remains warm, stopping training")

    def __exit__(self, *exc):
        self.cool()
