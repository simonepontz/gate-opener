import pytest

from gate_opener.config import HomeAssistantConfig
from gate_opener.hass import HomeAssistant, HomeAssistantError


def client(fake, token="good", **kwargs):
    kwargs.setdefault("entity_id", "cover.gate")
    return HomeAssistant(HomeAssistantConfig(url=fake.url, **kwargs), token)


def test_cover_is_opened(fake_ha):
    client(fake_ha).open_gate()
    assert fake_ha.calls == [("/api/services/cover/open_cover", {"entity_id": "cover.gate"})]


@pytest.mark.parametrize(
    "entity, path",
    [
        ("button.gate", "/api/services/button/press"),
        ("switch.gate", "/api/services/switch/turn_on"),
        ("script.open_gate", "/api/services/script/turn_on"),
    ],
)
def test_other_entity_types(fake_ha, entity, path):
    client(fake_ha, entity_id=entity).open_gate()
    assert fake_ha.calls == [(path, {"entity_id": entity})]


def test_open_gate_is_left_alone(fake_ha):
    fake_ha.state = "open"
    client(fake_ha).open_gate()
    client(fake_ha, entity_id="button.gate", state_entity="cover.gate").open_gate()
    assert fake_ha.calls == []


def test_yaml_on_means_on(fake_ha):
    fake_ha.state = "on"
    client(fake_ha, skip_when_state=[True]).open_gate()
    assert fake_ha.calls == []


def test_no_command_if_state_is_unknown_to_us(fake_ha):
    fake_ha.state = "unavailable"
    with pytest.raises(HomeAssistantError):
        client(fake_ha).open_gate()
    with pytest.raises(HomeAssistantError):
        client(fake_ha, entity_id="button.gate", state_entity="cover.typo").open_gate()
    assert fake_ha.calls == []


def test_errors_say_if_the_command_may_have_arrived(fake_ha):
    button = {"entity_id": "button.gate"}
    with pytest.raises(HomeAssistantError) as err:
        client(fake_ha, token="bad", **button).open_gate()
    assert not err.value.maybe_sent
    fake_ha.fail = 302
    with pytest.raises(HomeAssistantError) as err:
        client(fake_ha, **button).open_gate()
    assert not err.value.maybe_sent
    fake_ha.fail = 500
    with pytest.raises(HomeAssistantError) as err:
        client(fake_ha, **button).open_gate()
    assert err.value.maybe_sent
    fake_ha.fail, fake_ha.delay = None, 0.6
    with pytest.raises(HomeAssistantError) as err:
        client(fake_ha, timeout_s=0.2, **button).open_gate()
    assert err.value.maybe_sent
