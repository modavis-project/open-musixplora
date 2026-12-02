"""Check the numbered Edition 1 website and API using public HTTP reads."""
import argparse
import json
from urllib.request import urlopen


def check(origin, research_indexes=False):
    origin = origin.rstrip('/')

    def get(path):
        with urlopen(origin + path, timeout=30) as response:
            if response.status != 200:
                raise ValueError(f'Unexpected HTTP {response.status} for {path}')
            return response.read()

    def data(path):
        return json.loads(get('/version/1/api/v1/' + path))

    def require(condition, error):
        if not condition:
            raise ValueError(error)

    get('/healthz')
    about = data('edition-description')
    require(about['edition']['id'] == 'ed-3d4263b7e07af35d2133' and about['edition']['number'] == 1,
            'Wrong numbered edition')
    require(about['edition']['issued'] == '2026-12-01'
            and about['edition']['source_data_cutoff'] == '2026-07-13'
            and about['edition']['expected_frequency'] == 'annual', 'Incorrect edition dates or expected frequency')
    require(about['coverage']['original_ids'] == 221004 and about['coverage']['privacy_masked_person_records'] == 22,
            'Incorrect record or masking total')
    require(data('navigator-links')['version'] == 'nl-5d29b6614a613e13fed8', 'Wrong Navigator revision')
    person, = data('entities/b3875')['navigator_links']['items']
    require(person['target_id'] == 'MDVS:ENTY:456H-7DSA-A' and
            person['person_profile']['navigator_url'] == 'https://navigator.modavis.org/people/JWV0-52K9-9',
            'Two-ID Navigator profile differs')
    register, = data('entities/a0792')['navigator_links']['items']
    require(register['target_id'] == 'MDVS:ENTY:87HZ-TGE6-6' and 'person_profile' not in register,
            'Register-only record changed')
    place = data('entities/1001002')
    require(place['type'] == 'Place' and place['label'] == 'Reckendorf' and place['navigator_links']['items'],
            'Linked place missing')
    require(data('entities/c0132%20')['id'] == 'c0132 ', 'Original ID lost trailing space')
    for language in ('de', 'en'):
        require(person['person_profile']['navigator_url'].encode() in get(f'/version/1/{language}/id/b3875'),
                f'Navigator profile missing in {language} HTML')
    require(data('entities?q=Silbermann&type=Person&limit=1')['items'], 'Search response empty')
    if research_indexes:
        require(get('/version/1/visualizations/relationship-topology.bin.gz').startswith(b'\x1f\x8b'),
                'Relationship graph topology unavailable')
        require(data('entities?type=Object&keys_min=1&limit=1')['items'], 'Keyboard filter unavailable')
        require(data('event-cohorts?year_from=1750&year_to=1759&limit=1')['total'] > 0, 'Event index unavailable')
    result = 'Verified Edition 1, masking total, Navigator links, place, exact IDs, search and bilingual HTML.'
    if research_indexes:
        result += ' Verified the relationship graph, keyboard filter and event index.'
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--origin', default='http://127.0.0.1:5487')
    p.add_argument('--research-indexes', action='store_true', help='Also probe the derived graph, keyboard and event indexes')
    args = p.parse_args()
    try:
        print(check(args.origin, args.research_indexes))
    except (OSError, ValueError, KeyError) as error:
        p.exit(1, f'Server verification failed: {error}\n')
