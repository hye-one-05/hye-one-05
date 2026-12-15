class CacheMissError(RuntimeError):
    """An explicitly offline run needs an observation not in its exact cache."""
