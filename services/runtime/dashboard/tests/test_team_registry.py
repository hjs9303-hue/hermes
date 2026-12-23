from routes.team_registry import AGENT_KR, ALL_PEOPLE, PEOPLE, person

def test_registry_names_match_canon():
    assert AGENT_KR['keyring_2'] == '키링2'
    assert AGENT_KR['keyring_4'] == '키링4'
    assert AGENT_KR['pickle_4'] == '피클2'
    assert AGENT_KR['pickle_2'] == '피클4'
    assert person('키링2') == 'keyring_2'
    assert person('키링4') == 'keyring_4'

def test_registry_people_counts():
    assert len(ALL_PEOPLE) == 20
    assert len(PEOPLE) == 15
