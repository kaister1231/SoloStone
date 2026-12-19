"""Offline test inputs. Keep only numeric slot shapes and allowlisted integer facts.
Run in an isolated build directory. Never publish the generated files."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

# IDs of the printed tags consulted by TableState.ReadPiece and CreateDrop.
TAGS = {2,3,2889,2919,2920,2921,2519,3778,202,1440,1464,1456,32,197,
        350,218,199,476,923,1637,2859,2129,2359,976,3567}
TARGETS = {'TB_BaconShop_DragBuy','TB_BaconShop_DragSell','TB_BaconShop_DragBuy_Spell'}

def shape(text):
    # Keep @ delimiters, including bare substitutions and repeated slots.
    return ' '.join(re.findall(r'#|\{[0-5]\}|@[1-6](?!\d)|@|[0-9]+',text))

def catalog(args, db):
    import UnityPy
    UnityPy.config.FALLBACK_UNITY_VERSION = args.unity
    package = UnityPy.load(str(args.dbf.resolve(strict=True)))
    def records(key):
        ptr, = (ptr for path,ptr in package.container.items() if path.endswith('/'+key+'.asset'))
        return ptr.deref().read_typetree()['Records']
    tags=defaultdict(dict)
    for row in records('CARD_TAG'):
        if row['m_tagId'] in TAGS and not row['m_isReferenceTag']:
            tags[row['m_cardId']][row['m_tagId']]=row['m_tagValue']
    want=set(db) | TARGETS | {k+'e' for k in db}
    out={}
    for row in records('CARD'):
        card=row['m_noteMiniGuid']
        # Include alternate definitions (e2 etc.) for the native gift audit.
        # This selects metadata only. The bridge owns all source/effect pairs.
        if card not in want and not (card.startswith('BG36_MidGameEffect_000') and
                                     tags[row['m_ID']].get(202)==6):continue
        locales=row['m_textInHand']['m_locValues']
        value=(locales[args.locale] if len(locales)>args.locale else '') or (locales[0] if locales else '')
        tagmap=tags[row['m_ID']]
        out[card]=(shape(value),tagmap,row['m_cardTextBuilderType'])
    if not TARGETS.issubset(out) or not all(out[k][1].get(1464) for k in TARGETS):
        raise ValueError('Missing native drop targets or slots')
    return out

def inputs(args):
    if Path(__file__).resolve().parent in (args.out.resolve(),*args.out.resolve().parents):
        raise ValueError('Keep these build inputs outside the source directory')
    db={r['id']:r for r in json.loads(args.cards.read_text(encoding='utf-8-sig'))['cards']}
    cards=catalog(args,db)
    lines=[]
    for card,(text,tags,kind) in sorted(cards.items()):
        lines.append('\t'.join([card,text,','.join(f'{k}={v}' for k,v in sorted(tags.items())),str(kind)]))
    args.out.mkdir(exist_ok=True,parents=True)
    (args.out/'numeric.tsv').write_text('\n'.join(lines)+'\n',encoding='utf8')
    print('Simulator definitions',len(db),'matched',len(set(db)&set(cards)),'missing',len(set(db)-set(cards)))
    if set(db)-set(cards):
        raise ValueError('Incomplete simulator coverage for this client')
    print('Drop slots',sorted((k,cards[k][1][1464]) for k in TARGETS))
    print('Battlecries',sum(218 in data[1] for k,data in cards.items() if k in db))
    if args.probe:
        gifts={}
        values=defaultdict(dict)
        for line in args.probe.read_text(encoding='utf-8-sig').splitlines():
            if line.startswith('GIFT|'):
                _,source,effect=line.split('|')
                if source in gifts or source not in db or effect not in cards:
                    raise ValueError('Duplicate or missing gift definition '+source+' '+effect)
                tags=cards[effect][1]
                if cards[source][1].get(202)!=5 or tags.get(202)!=6 or tags.get(976):
                    raise ValueError('Expected a gift spell and a visible enchantment '+source+' '+effect)
                gifts[source]=effect
            if line.startswith('PREVIEW|'):
                _,card,idx,nums=line.split('|')
                if idx in values[card] or card not in db or not re.fullmatch(r'-?\d+(,-?\d+)*',nums):
                    raise ValueError('Inconsistent catalog output')
                values[card][idx]=nums
        if not gifts:
            raise ValueError('Missing gift audit. Rebuild the matching preview_catalog probe.')
        print('Gift definitions',len(gifts))
        if not values or not all(set(v)=={'0','1'} for v in values.values()):
            raise ValueError('Missing or incomplete preview run')
        previews=['\t'.join((k,'1' if db[k]['hp']>0 else '0',v['0'],v['1'])) for k,v in sorted(values.items())]
        (args.out/'previews.tsv').write_text('\n'.join(previews)+'\n',encoding='utf8')
        print('Preview scripts',len(values),'missing client definitions',len(set(values)-set(cards)))
    else:
        (args.out/'previews.tsv').unlink(missing_ok=True)
    (args.out/'coverage.tsv').unlink(missing_ok=True)
    return db,cards

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cards',type=Path,required=True)
    p.add_argument('--dbf',type=Path,required=True)
    p.add_argument('--unity',required=True)
    p.add_argument('--locale',type=int,default=12,help='12 for zhCN in this client, 0 for enUS')
    p.add_argument('--probe',type=Path)
    p.add_argument('--out',type=Path,required=True)
    inputs(p.parse_args())
