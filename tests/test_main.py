import subprocess
import sys

from xisobot.__main__ import only_copy


def test_second_copy_is_refused_until_the_first_ends(tmp_path):
    path = str(tmp_path / "x.lock")
    code = f"from xisobot.__main__ import only_copy; print(only_copy({path!r}) is None)"

    def refused():
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()

    held = only_copy(path)
    assert refused() == "True"
    held.close()
    assert refused() == "False"
