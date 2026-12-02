"""Package a finished static site for transfer and verify every archived file against the site."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import zipfile


def checksum(stream):
    sha = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1 << 20), b''):
        sha.update(chunk)
    return sha.hexdigest()


def package(site, output):
    site = site.resolve()
    output = output.resolve()
    if output.exists() or output.is_relative_to(site):
        raise ValueError('Choose a new ZIP outside the site directory')
    for required in ('.nojekyll', 'index.html', 'editions.json'):
        if not (site/required).is_file():
            raise ValueError('Missing static site entry point: ' + required)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        archive = Path(temp)/'pages.zip'
        expected = {}
        total = 0
        with zipfile.ZipFile(archive, 'x') as writer:
            for path in sorted(site.rglob('*')):
                if path.is_symlink():
                    raise ValueError('Static distribution contains a symbolic link: ' + str(path))
                if not path.is_file():
                    continue
                name = path.relative_to(site).as_posix()
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = zipfile.ZIP_STORED if path.suffix in ('.zip','.gz','.deflate','.jpg') else zipfile.ZIP_DEFLATED
                with path.open('rb') as source, writer.open(info, 'w') as target:
                    shutil.copyfileobj(source,target,1 << 20)
                with path.open('rb') as source:
                    expected[name] = checksum(source)
                total += path.stat().st_size
        with zipfile.ZipFile(archive) as reader:
            if reader.namelist() != list(expected):
                raise ValueError('ZIP inventory does not match the static site')
            for name, original in expected.items():
                with reader.open(name) as source:
                    if checksum(source) != original:
                        raise ValueError('File differs after ZIP packaging: ' + name)
        with archive.open('rb') as source:
            sha = checksum(source)
        try:
            os.link(archive, output)
        except OSError as exc:
            if exc.errno not in {errno.EPERM, errno.ENOSYS, errno.EOPNOTSUPP, errno.EXDEV}:
                raise
            # Some cluster filesystems disable hard links. Reserve the destination
            # exclusively before atomically installing the verified sibling file.
            with output.open('xb'):
                pass
            try:
                os.replace(archive, output)
            except BaseException:
                output.unlink()
                raise
    return {'zip':output.name, 'sha256':sha, 'zip_bytes':output.stat().st_size,
            'unpacked_bytes':total, 'files':len(expected)}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('site',type=Path)
    p.add_argument('output',type=Path)
    args=p.parse_args()
    print(json.dumps(package(args.site,args.output),indent=2))
