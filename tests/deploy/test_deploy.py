import re
from pathlib import Path

SCRIPT = (Path(__file__).parents[2] / "deploy/deploy.sh").read_text()


def test_a_deploy_and_a_rollback_both_clean_up_images_and_build_cache():
    body = SCRIPT.split("prune_images() {")[1].split("\n}")[0]
    assert "docker builder prune --keep-storage" in body and "docker rmi" in body
    assert len(re.findall(r"^\s+prune_images$", SCRIPT, re.MULTILINE)) == 2  # after a rollback and after a successful deploy
    assert SCRIPT.index("prune_images() {") < SCRIPT.index("read_state\n")  # defined before it is called


def test_the_cleanup_never_stops_a_deploy():
    body = SCRIPT.split("prune_images() {")[1].split("\n}")[0]
    assert body.count("|| true") >= 2  # the set -e of the script must not turn a refused removal into a failed deploy
