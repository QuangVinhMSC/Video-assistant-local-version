from concurrent.futures import ThreadPoolExecutor

_executor = ThreadPoolExecutor(max_workers=1)


def submit_job(fn, *args, **kwargs):
    return _executor.submit(fn, *args, **kwargs)
