import copy
import json

import pytest

from scripts import retire_public_research_service as retirement


def info(service, cid, image="sha256:old", running=True, network="container:public"):
    return {"Id": cid, "Image": image,
            "Config": {"Labels": {"com.docker.compose.project": "kstock",
                                    "com.docker.compose.service": service,
                                    "com.docker.compose.oneoff": "False",
                                    "com.docker.compose.container-number": "1",
                                    "org.opencontainers.image.revision": "a" * 40},
                       "Env": ["TZ=Asia/Seoul"], "Cmd": ["python", "-m", "research"],
                       "Entrypoint": None, "WorkingDir": "/app", "User": "",
                       "Healthcheck": {"Test": ["CMD", "true"], "Interval": 10_000_000_000}},
            "HostConfig": {"NetworkMode": network, "RestartPolicy": {"Name": "unless-stopped"}},
            "Mounts": [{"Type": "bind", "Source": "/srv/kstock/cache", "Destination": "/app/cache", "RW": True}],
            "State": {"Running": running, "Health": {"Status": "healthy"}}}


@pytest.fixture
def docker(monkeypatch):
    containers = {"public": info("public-api", "public"),
                  "research": info(retirement.SERVICE, "research")}
    commands = []

    def run(*args):
        commands.append(args)
        if args[:2] == ("docker", "inspect"):
            return json.dumps([containers[args[2]]])
        if args[:2] == ("docker", "ps"):
            service = next(a.split("=", 2)[-1] for a in args
                           if a.startswith("label=com.docker.compose.service="))
            return "\n".join(k for k, v in containers.items()
                             if v["Config"]["Labels"].get("com.docker.compose.service") == service)
        if args[:3] == ("docker", "image", "inspect"):
            return json.dumps([{"Config": containers["research"]["Config"]}])
        if args[:2] == ("docker", "stop"):
            containers[args[-1]]["State"]["Running"] = False
        if args[:2] == ("docker", "rm"):
            del containers[args[-1]]
        if args[:2] == ("docker", "compose"):
            old = containers.pop("research")
            old.update(Id="restored")
            old["HostConfig"]["NetworkMode"] = "container:public"
            old["State"]["Running"] = "up" in args and "--no-start" not in args
            containers["restored"] = old
        return ""

    monkeypatch.setattr(retirement, "run", run)
    return containers, commands


def test_capture_stop_and_exact_finalization(tmp_path, docker):
    containers, commands = docker
    retirement.capture(tmp_path, tmp_path, "public")
    receipt = json.loads((tmp_path / retirement.RECEIPT).read_text())
    assert receipt["container"] == "research" and receipt["running"]
    saved = json.loads((tmp_path / retirement.OVERRIDE).read_text())["services"][retirement.SERVICE]
    assert saved["network_mode"] == "service:public-api"
    assert saved["environment"] == ["TZ=Asia/Seoul"]
    with pytest.raises(ValueError, match="running"):
        retirement.transition("finalize", tmp_path, tmp_path)
    retirement.transition("stop", tmp_path, tmp_path)
    retirement.transition("finalize", tmp_path, tmp_path)
    assert "research" not in containers
    assert ("docker", "rm", "research") in commands
    assert not any("--remove-orphans" in c for c in commands)


@pytest.mark.parametrize("was_running", [True, False])
def test_rollback_recreates_captured_state_on_restored_api(tmp_path, docker, was_running):
    containers, commands = docker
    containers["research"]["State"]["Running"] = was_running
    retirement.capture(tmp_path, tmp_path, "public")
    (tmp_path / "public-api.image-id").write_text("sha256:old")
    retirement.transition("stop", tmp_path, tmp_path)
    retirement.transition("rollback", tmp_path, tmp_path)
    assert containers["restored"]["State"]["Running"] == was_running
    assert containers["restored"]["HostConfig"]["NetworkMode"] == "container:public"
    assert not any(c[:2] == ("docker", "start") for c in commands)


def test_rollback_rejects_unrestored_public_image(tmp_path, docker):
    containers, _ = docker
    retirement.capture(tmp_path, tmp_path, "public")
    (tmp_path / "public-api.image-id").write_text("sha256:old")
    containers["public"]["Image"] = "sha256:new"
    with pytest.raises(ValueError, match="public-api image mismatch"):
        retirement.transition("rollback", tmp_path, tmp_path)


def test_replaced_or_duplicate_retirement_target_is_not_touched(tmp_path, docker):
    containers, commands = docker
    retirement.capture(tmp_path, tmp_path, "public")
    containers["another"] = copy.deepcopy(containers["research"])
    with pytest.raises(ValueError, match="multiple"):
        retirement.transition("stop", tmp_path, tmp_path)
    del containers["research"]
    with pytest.raises(ValueError, match="replaced"):
        retirement.transition("stop", tmp_path, tmp_path)
    assert not any(c[:2] in {("docker", "stop"), ("docker", "rm")} for c in commands)


def test_rollback_rejects_replaced_target_before_any_mutation(tmp_path, docker):
    containers, commands = docker
    retirement.capture(tmp_path, tmp_path, "public")
    (tmp_path / "public-api.image-id").write_text("sha256:old")
    containers["foreign"] = containers.pop("research")
    commands.clear()
    with pytest.raises(ValueError, match="replaced outside"):
        retirement.transition("rollback", tmp_path, tmp_path)
    assert not any(c[:2] == ("docker", "compose") for c in commands)


def test_retirement_preserves_one_off_containers(tmp_path, docker):
    containers, _ = docker
    containers["oneoff"] = copy.deepcopy(containers["research"])
    containers["oneoff"]["Config"]["Labels"]["com.docker.compose.oneoff"] = "True"
    retirement.capture(tmp_path, tmp_path, "public")
    retirement.transition("stop", tmp_path, tmp_path)
    retirement.transition("finalize", tmp_path, tmp_path)
    assert "oneoff" in containers


def test_compose_lowercase_false_is_not_mistaken_for_absence(tmp_path, docker):
    containers, _ = docker
    containers["research"]["Config"]["Labels"]["com.docker.compose.oneoff"] = "false"
    retirement.capture(tmp_path, tmp_path, "public")
    assert json.loads((tmp_path / retirement.RECEIPT).read_text())["present"]


def test_absent_service_stays_absent(tmp_path, docker):
    containers, _ = docker
    del containers["research"]
    retirement.capture(tmp_path, tmp_path, "public")
    for action in ("stop", "rollback", "finalize"):
        retirement.transition(action, tmp_path, tmp_path)
    assert not json.loads((tmp_path / retirement.RECEIPT).read_text())["present"]
