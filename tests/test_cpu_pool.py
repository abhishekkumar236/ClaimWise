import os
from concurrent.futures.process import BrokenProcessPool

import pytest

from claimwise.workers.cpu_pool import CpuPool


def square(n: int) -> int:
    return n * n


def report_pid(_: int) -> int:
    return os.getpid()


def die(_: int) -> int:
    os._exit(1)  # what an out-of-memory kill looks like to the pool


def test_size_is_a_percentage_of_cpus() -> None:
    cpus = os.process_cpu_count() or 1
    for percent, expected in [(100, cpus), (50, max(1, cpus // 2)), (1, 1)]:
        pool = CpuPool(percent)
        assert pool.size == expected
        pool.close()


async def test_runs_work_in_other_processes() -> None:
    pool = CpuPool(100)
    try:
        assert await pool.run(square, 7) == 49
        assert await pool.run(report_pid, 0) != os.getpid()
    finally:
        pool.close()


async def test_replaces_itself_after_a_process_dies() -> None:
    pool = CpuPool(25)
    try:
        with pytest.raises(BrokenProcessPool):
            await pool.run(die, 0)
        assert await pool.run(square, 3) == 9  # the next job runs on a fresh pool
    finally:
        pool.close()
