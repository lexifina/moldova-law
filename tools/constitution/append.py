"""Adds two instruments the Constitution names to international/, as reference texts, in English (Romanian is not
an authentic language of either):

- --part udhr: the Universal Declaration of Human Rights (1948). Article 4(1) of the Constitution requires its
  provisions on human rights and freedoms to be interpreted and applied in accordance with the Universal
  Declaration of Human Rights and the covenants and treaties to which the Republic of Moldova is a party.
- --part charter: the Charter of the United Nations (1945), as amended in 1963, 1965 and 1971. Article 8(1) of the
  Constitution commits the Republic to observe the Charter of the United Nations.

Run from the repository root with standard-library Python 3.9 or later:

    python tools/constitution/append.py --src DIR --part udhr|charter            # write the folder
    python tools/constitution/append.py --src DIR --part udhr|charter --check    # compare with HEAD
    python tools/constitution/append.py --src DIR --part udhr|charter --commit   # write, then commit

What it does:

1. Source. The English text on the United Nations website (PARTS[...]['url']), saved in DIR if absent and checked
   against its sha256.
2. Text. Headings of the page open the parts: for the Declaration the <h2> "Preamble" and "Article 1" to
   "Article 30"; for the Charter the <h2> "Preamble", "Chapter ..." and "Note on Amendments ..." and the <h3>
   "Article 1" to "Article 111". Under each, every <p> (and any other <h3>, as the
   Charter's preamble headings) is a paragraph and every list item is a paragraph that
   starts with its number or letter ("1.", "a."), a nested list's items following their parent item. Markup is
   removed; non-breaking spaces become spaces. A Charter chapter heading is the first line of the first article
   file it opens on ("## Chapter I: Purposes and Principles").
3. Files: preamble.md, art-NNN.md ("# Article N" then the paragraphs), for the Charter note-on-amendments.md, and
   README.md. The build stops unless every article is found once, in order.
4. --commit: author the adopting body, with an address that cannot exist; committer Lexifina, dated now (never
   before HEAD's committer date). The Declaration (adopted 1948-12-10) is dated 1970-01-01 noon, the true date in
   the In-force trailer. The Charter text, which includes its amendments, is dated noon (-04:00, New York) on
   1973-09-24, the day the last amendment (to Article 61) came into force, as the page's note on amendments says.
"""
import argparse
import hashlib
import html
import os
import re
import subprocess
import sys
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

PARTS = {
    'udhr': dict(url='https://www.un.org/en/about-us/universal-declaration-of-human-rights', file='udhr.html',
                 sha256='9ded679004a251b25851a6f7c86acd7756fbc0ca02d831b26ea774739cc9bc97', out=Path('international/universal-declaration-of-human-rights'),
                 articles=30, art_tag='h2', author=('United Nations General Assembly', 'udhr-1948@un.invalid'),
                 date='1970-01-01T12:00:00+00:00', in_force='1948-12-10',
                 title='Universal Declaration of Human Rights, 1948',
                 named='Article 4(1) of the Constitution requires its provisions on human rights and freedoms to be '
                       'interpreted and applied in accordance with the Universal Declaration of Human Rights and the '
                       'covenants and treaties to which the Republic of Moldova is a party.',
                 facts='Adopted and proclaimed by the United Nations General Assembly in resolution 217 A (III) at '
                       'Paris on 10 December 1948.'),
    'charter': dict(url='https://www.un.org/en/about-us/un-charter/full-text', file='charter.html',
                    sha256='46ba26df10166072ebe4d3c8662ccf7ff32b72982d2a51f6aafda12488af66bf', out=Path('international/charter-of-the-united-nations'),
                    articles=111, art_tag='h3', author=('Charter of the United Nations', 'un-charter-1945@un.invalid'),
                    date='1973-09-24T12:00:00-04:00', in_force='1973-09-24',
                    title='Charter of the United Nations, 1945 (as amended)',
                    named='Article 8(1) of the Constitution commits the Republic of Moldova to observe the Charter of '
                          'the United Nations.',
                    facts='Signed at San Francisco on 26 June 1945; in force on 24 October 1945. Amendments to '
                          'Articles 23, 27 and 61 (in force 31 August 1965), to Article 109 (12 June 1968) and to '
                          'Article 61 (24 September 1973) are incorporated, as the page\'s note on amendments '
                          '(`note-on-amendments.md`) describes.'),
}
README = """# {title}

Reference text named by the Constitution. {named}

- {facts}
- Text: English (Romanian is not one of its authentic languages), from the United Nations website, <{url}>
  (sha256 `{sha}`), retrieved 2026-12-10.
- Files: `preamble.md` and `art-NNN.md` (Articles 1 to {n}){extra}.

Rebuilt by `tools/constitution/append.py --part {part}`.
"""


class Blocks(HTMLParser):
    """Collects headings (h2/h3) and paragraphs (p, li with its number) in document order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.buf, self.kind, self.lists = [], None, None, []

    def flush(self):
        if self.buf is not None:
            text = re.sub(r'\s+', ' ', ''.join(self.buf).replace('\xa0', ' ')).strip()
            if text:
                self.out.append((self.kind, text))
        self.buf = None

    def handle_starttag(self, tag, attrs):
        if tag in ('h2', 'h3', 'p'):
            self.flush()
            self.buf, self.kind = [], tag
        elif tag == 'ol' or tag == 'ul':
            self.flush()
            self.lists.append([dict(attrs).get('class', ''), 0])
        elif tag == 'li' and self.lists:
            self.flush()
            self.lists[-1][1] += 1
            cls, n = self.lists[-1]
            label = '%s. ' % (chr(96 + n) if 'latin' in cls or 'alpha' in cls else n) if tag == 'li' and \
                not cls.startswith('menu') else ''
            self.buf, self.kind = [label], 'p'

    def handle_endtag(self, tag):
        if tag in ('h2', 'h3', 'p', 'li'):
            self.flush()
        elif tag in ('ol', 'ul') and self.lists:
            self.flush()
            self.lists.pop()

    def handle_data(self, data):
        if self.buf is not None:
            self.buf.append(data)


def build(part, src):
    c = PARTS[part]
    page = Path(src) / c['file']
    if not page.exists():
        req = urllib.request.Request(c['url'], headers={'User-Agent': 'Mozilla/5.0'})
        page.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    raw = page.read_bytes()
    if hashlib.sha256(raw).hexdigest() != c['sha256']:
        sys.exit('unexpected source file: sha256 ' + hashlib.sha256(raw).hexdigest())
    text = raw.decode('utf-8')
    start = text.index('>Preamble<') - 200
    end = text.index('</div>', text.rindex('Article %d<' % c['articles']))
    if part == 'charter':
        end = text.index('</div>', text.index('Note on Amendments'))
    parser = Blocks()
    parser.feed(text[text.index('<h2', start):end])
    parser.flush()
    files, current, expected, chapter = {}, None, 1, None
    for kind, t in parser.out:
        if kind == 'h2' and t == 'Preamble':
            current = 'preamble.md'
            files[current] = ['# Preamble']
        elif kind == c['art_tag'] and re.fullmatch(r'Article \d+', t):
            n = int(t.split()[1])
            if n != expected:
                sys.exit('article %d found where %d expected' % (n, expected))
            expected += 1
            current = 'art-%03d.md' % n
            files[current] = ['# ' + t] + (['## ' + chapter] if chapter else [])
            chapter = None
        elif kind == 'h2' and t.startswith('Chapter '):
            chapter = t
        elif kind == 'h2' and t.startswith('Note on Amendments'):
            current = 'note-on-amendments.md'
            files[current] = ['# ' + t]
        elif current is None:
            continue
        elif kind == 'h2':
            sys.exit('unexpected heading: ' + t)
        else:
            files[current].append(t)
    if expected != c['articles'] + 1 or chapter:
        sys.exit('expected %d articles, found %d' % (c['articles'], expected - 1))
    out = {k: '\n'.join(v) + '\n' for k, v in files.items()}
    out['README.md'] = README.format(title=c['title'], named=c['named'], facts=c['facts'], url=c['url'],
                                     sha=c['sha256'], n=c['articles'], part=part,
                                     extra=', `note-on-amendments.md`' if part == 'charter' else '')
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--part', choices=sorted(PARTS), required=True)
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--commit', action='store_true')
    args = ap.parse_args()
    c = PARTS[args.part]
    files, out = build(args.part, args.src), c['out']
    if args.check:
        ok = sum(subprocess.run(['git', 'show', 'HEAD:%s/%s' % (out.as_posix(), name)],
                                capture_output=True).stdout.decode('utf-8') == text for name, text in files.items())
        print('%d/%d files match HEAD' % (ok, len(files)))
        return
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_bytes(text.encode('utf-8'))
    print(len(files), 'files written')
    if args.commit:
        head = int(subprocess.run(['git', 'log', '-1', '--format=%ct'], capture_output=True, text=True).stdout)
        env = dict(os.environ, GIT_AUTHOR_NAME=c['author'][0], GIT_AUTHOR_EMAIL=c['author'][1],
                   GIT_AUTHOR_DATE=c['date'], GIT_COMMITTER_DATE='@%d +0000' % max(int(time.time()), head + 1))
        subprocess.run(['git', 'add', '--sparse', '--', out.as_posix(), 'tools/constitution/append.py'], check=True)
        msg = ('%s: reference text named by the Constitution\n\nEnglish text from the United Nations website.%s\n\n'
               'In-force: %s\nSource: %s\nKind: reference\n') % (
            c['title'], ' Adopted before 1970, so dated 1970-01-01; the true date is in the In-force trailer.'
            if c['date'].startswith('1970') else '', c['in_force'], c['url'])
        subprocess.run(['git', '-c', 'user.name=Lexifina', '-c', 'user.email=moldova-law@lexifina.com',
                        'commit', '-q', '-m', msg], check=True, env=env)


if __name__ == '__main__':
    main()
