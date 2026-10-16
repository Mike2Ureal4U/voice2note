"""Short, filesystem-safe topic labels for generated notes."""
import re
from collections import Counter


def topic_label(value: str = '', fallback: str = '') -> str:
    # Letters and numbers only: no Windows path characters or Obsidian link syntax.
    words = re.findall(r'[^\W_]+', value, flags=re.UNICODE) if isinstance(value, str) else []
    words = [word[:30] for word in words if not word.isdecimal()]
    if words:
        return ' '.join(words[:2]).lower()
    stop = set('a an the and or but of to in on at for from with by is are was were be been being '
               'it its this that these those as i we you they he she my our your their his her '
               'have has had do does did will would can could should about into how what when '
               'where which who why not also than then so just very some any all more most '
               'speaker discusses discussed explains describes summary note transcript'.split())
    candidates = [w.lower() for w in re.findall(r'[^\W_]+', fallback, flags=re.UNICODE)
                  if len(w) > 2 and not w.isdecimal() and w.lower() not in stop]
    return ' '.join(word[:30] for word, _ in Counter(candidates).most_common(2)) or 'untitled'
