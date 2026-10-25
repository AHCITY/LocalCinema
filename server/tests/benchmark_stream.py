"""Small loopback comparison against tests/run_ui_server.py, never production."""
import concurrent.futures
import http.client
import json
import statistics
import time


def request(path, body=None, headers=None):
    connection = http.client.HTTPConnection('127.0.0.1', 8765, timeout=10)
    connection.request('POST' if body else 'GET', path, json.dumps(body) if body else None,
                       {'Content-Type': 'application/json', **(headers or {})})
    response = connection.getresponse()
    data = response.read()
    result = response.status, dict(response.getheaders()), data
    connection.close()
    return result


if __name__ == '__main__':
    code, headers, body = request('/api/profile/login', {'id': '0'*31+'1', 'pin': '1234'})
    assert code == 200
    auth = {'Cookie': headers['Set-Cookie'].split(';')[0]}
    items = json.loads(request('/api/library', headers=auth)[2])['videos']
    item = next(v for v in items if v['name'] == 'Wide')
    size = 256*1024
    def chunk(index):
        start = (index*size) % (item['size']-size)
        connection = http.client.HTTPConnection('127.0.0.1',8765,timeout=10)
        before = time.perf_counter()
        connection.request('GET','/media/'+item['id'],headers={**auth,'Range':f'bytes={start}-{start+size-1}'})
        response = connection.getresponse()
        first = response.read(1)
        latency = time.perf_counter()-before
        data = first+response.read()
        assert response.status == 206 and len(data) == size
        connection.close()
        return latency
    before = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        times = list(pool.map(chunk,range(32)))
    elapsed = time.perf_counter()-before
    print(json.dumps({'requests':32,'concurrent_clients':4,'MiB':8,'seconds':round(elapsed,3),
                      'median_first_byte_ms':round(statistics.median(times)*1000,2)},indent=2))
