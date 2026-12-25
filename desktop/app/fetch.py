"""Downloads one Hugging Face model into the shared cache: `python fetch.py author/name`. Prints JSON lines
{"done", "total"} while it runs and {"path"} at the end. Files that are complete are not downloaded again."""
import json
import os
import sys
import threading

SKIP = ["*.md", "*.png", "*.jpg", "*.gif", "*.mp4", "*.mp3", ".gitattributes", "*.onnx", "*.msgpack", "*.h5"]


def main(repo):
    from fnmatch import fnmatch
    from huggingface_hub import HfApi, constants, snapshot_download
    info = HfApi().model_info(repo, files_metadata=True)
    files = [s for s in info.siblings if not any(fnmatch(s.rfilename, p) for p in SKIP)]
    total = sum(s.size or 0 for s in files)
    blobs = os.path.join(constants.HF_HUB_CACHE, "models--" + repo.replace("/", "--"), "blobs")
    names = {(s.lfs.sha256 if s.lfs else s.blob_id) for s in files}
    over = threading.Event()

    def watch():
        while not over.wait(0.5):
            done = 0
            try:
                for f in os.scandir(blobs):
                    if f.name.split(".")[0] in names:  # finished blobs and their .incomplete parts
                        done += f.stat().st_size
            except OSError:
                pass
            print(json.dumps({"done": min(done, total), "total": total}), flush=True)
    t = threading.Thread(target=watch, daemon=True)
    t.start()
    path = snapshot_download(repo, ignore_patterns=SKIP, max_workers=4)
    over.set()
    t.join()
    print(json.dumps({"done": total, "total": total, "path": path}), flush=True)


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as e:
        print("%s: %s" % (type(e).__name__, str(e).split("\n")[0]), file=sys.stderr)
        sys.exit(1)
