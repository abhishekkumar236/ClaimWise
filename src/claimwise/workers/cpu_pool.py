import asyncio
import os
import signal
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool


def _ignore_ctrl_c() -> None:
    """Runs in each pool process. Ctrl+C reaches every process in the console; only the main
    process should react, so it can stop cleanly instead of every worker crashing at once."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


class CpuPool:
    """Processes for CPU-heavy work, sized as a percentage of this machine's CPUs.

    cpu_percent=50 on 12 CPUs -> 6 processes. The function you run must be importable
    (a top-level function or a method of a top-level class); its arguments and result are copied.
    """

    def __init__(self, cpu_percent: int) -> None:
        cpus = os.process_cpu_count() or 1
        self.size = max(1, cpus * cpu_percent // 100)
        self._executor = self._new_executor()

    async def run[T, *Ts](self, fn: Callable[[*Ts], T], *args: *Ts) -> T:
        executor = self._executor
        loop = asyncio.get_running_loop()
        try:
            return await loop.run_in_executor(executor, fn, *args)
        except BrokenProcessPool:
            # A process died (out of memory, crash). The whole pool is unusable now: replace it once.
            if executor is self._executor:
                self._executor = self._new_executor()
                executor.shutdown(wait=False, cancel_futures=True)
            raise

    def close(self) -> None:
        self._executor.shutdown(cancel_futures=True)

    def _new_executor(self) -> ProcessPoolExecutor:
        return ProcessPoolExecutor(max_workers=self.size, initializer=_ignore_ctrl_c)
