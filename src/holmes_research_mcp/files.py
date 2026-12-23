"""Verify a private snapshot at both ends; publish via atomic no-clobber link."""

import os
import shutil
import tempfile
import uuid
from pathlib import Path

from .policy import SECRET, Refuse, check_tree, clean_output, hashfile, local, parts


def browse(ssh, path, listing, offset, limit):
    data = ssh.call(
        "list" if listing else "read", path=path, offset=offset, limit=limit, guard=SECRET.pattern
    )
    if listing:
        allowed = []
        for item in data["entries"]:
            try:
                parts(item["name"])
            except Refuse:
                continue
            allowed.append(item)
        data["entries"] = allowed
    else:
        if SECRET.search(data.pop("context")):
            raise Refuse("SENSITIVE_CONTENT")
        data["text"] = clean_output(data["text"])
    return data


def transfer(ssh, base, p, upload, proof):
    dest = local(base, p["local_path"], upload)
    nonce = uuid.uuid4().hex
    args = dict(path=p["remote_path"], nonce=nonce, upload=upload)
    with tempfile.TemporaryDirectory(prefix="hrm-", dir=dest.parent) as temporary:
        folder = check_tree(Path(temporary))
        stage = folder / "payload"
        if upload:
            with dest.open("rb") as src, stage.open("xb") as dst:
                if os.fstat(src.fileno()).st_nlink != 1:
                    raise Refuse("NOT_REGULAR")
                shutil.copyfileobj(src, dst, 1024 * 1024)
                dst.flush()
                os.fsync(dst.fileno())
            if hashfile(stage) != proof:
                raise Refuse("SOURCE_CHANGED")
        result = {}
        try:
            prepared = ssh.call("file_prepare", **args)
            ssh.transfer(nonce, upload, folder)
            if upload:
                result = ssh.call("file_publish", proof=proof, **args)
                if result != proof:
                    raise Refuse("INTEGRITY")
            else:
                result = hashfile(check_tree(stage))
                if result != prepared:
                    raise Refuse("INTEGRITY")
                with stage.open("rb+") as f:
                    os.fsync(f.fileno())
                os.link(stage, local(base, p["local_path"], False))
        finally:
            try:
                ssh.call("file_clean", **args)
            except Refuse:
                result["cleanup_warning"] = "STAGING_UNCONFIRMED"
    return result
