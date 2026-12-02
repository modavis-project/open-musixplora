"""Install an edition's verified index payload and its descriptor on the same filesystem."""
import fcntl
import os


def install_pair(staging, destination, payload, receipt):
    # Builders stage under the target directory. Serialize the short commit and make
    # the descriptor visible only after the completed database can be opened.
    directory = os.open(destination, os.O_RDONLY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        for name in (payload, receipt):
            if os.path.lexists(destination / name):
                raise FileExistsError(destination / name)
        (staging / payload).rename(destination / payload)
        try:
            (staging / receipt).rename(destination / receipt)
        except OSError:
            (destination / payload).rename(staging / payload)
            raise
    finally:
        os.close(directory)
