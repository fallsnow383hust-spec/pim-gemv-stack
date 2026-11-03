"""Use the original selected-stream receiver and audit with the new deadline and output paths."""
import sys

import local_common as common


def main(mode):
    first = common.REPORT
    common.REPORT = first.parent / "qwen32b-rss-20261103"
    common.guard()
    if mode == "receive":
        from receive_stream import main as receive
        sys.argv[1:] = ["qwen32b-first-v1", "selected"]
        previous = sum(p.stat().st_size for p in (first / "traces").rglob("*") if p.is_file())
        receive("/home/xfy/projects/pim-gemv-stack-stage512-20260927/qwen32b-rss-20261103-v1", previous)
    else:
        sys.path.insert(0, str(first / "source/python-deps"))
        from audit_first_capture import main as audit
        audit()


if __name__ == "__main__":
    assert sys.argv[1:] in (["receive"], ["audit"])
    main(sys.argv[1])
