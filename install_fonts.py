"""可选：python install_fonts.py。仅下载并校验晴签字体和对应的 OFL 授权。"""
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen


SOURCES = [
    ('google/fonts/97b86ff6f36da243cc5de16185f9e82eebec2970/ofl/mashanzheng/',
     'MaShanZheng-Regular.ttf', '6d2546bb189c732a8ca29af9e22457b152387d158aa459e4ac2ce1e51788b7fb'),
    ('lxgw/LxgwWenKai-Lite/99ff9e4f4507cbb64ca61588ad8dd89a5d3293e0/',
     'fonts/TTF/LXGWWenKaiLite-Regular.ttf', 'f799a538a3355877e597a0ae04050e897932c9ae7689eb9227c2953c5dd549ea'),
]


def install():
    folder = Path(__file__).parent / 'font'
    folder.mkdir(exist_ok=True)
    for base, path, digest in SOURCES:
        url = 'https://raw.githubusercontent.com/' + base
        with urlopen(url + path, timeout=60) as response:
            data = response.read()
        if sha256(data).hexdigest() != digest:
            raise ValueError('字体校验失败: ' + path)
        target = folder / Path(path).name
        with urlopen(url + 'OFL.txt', timeout=30) as response:
            target.with_suffix('.OFL.txt').write_bytes(response.read())
        target.write_bytes(data)
        print(target.name)


if __name__ == '__main__':
    install()
