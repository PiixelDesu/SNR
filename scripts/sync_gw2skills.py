
"""Sync GW2Skills quicklinks into SNR's native build + equipment data."""
import base64, html, json, re, subprocess, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BUILDS=ROOT/'data'/'builds.json'
ROAMING=ROOT/'data'/'roaming.json'
GUILDIES=ROOT/'data'/'guildies.json'
OUT=ROOT/'data'/'gw2-build-codes.json'
ITEM_CACHE=ROOT/'data'/'gw2-item-cache.json'
ITEM_ASSETS=ROOT/'assets'/'gw2'/'items'
CLASS_ASSETS=ROOT/'assets'/'gw2'/'classes'
CLASS_ICONS=ROOT/'data'/'gw2-class-icons.json'
WEAPON_ASSETS=ROOT/'assets'/'gw2'/'weapons'
WEAPON_ICONS=ROOT/'data'/'gw2-weapon-icons.json'
MECH_DEBUG=ROOT/'data'/'gw2-mechanics-debug.json'
GW2SYNC_AGENT='SNR-Builds/3.0 (+https://github.com/PiixelDesu/SNR)'
B64=re.compile(r'(?<![A-Za-z0-9+/_-])([A-Za-z0-9+/_-]{36,}={0,2})(?![A-Za-z0-9+/_-])')
BRACKETED=re.compile(r'\[\s*&\s*([A-Za-z0-9+/_=-]{20,})\s*\]')

ARMOR={'helm':'Head','shoulders':'Shoulders','coat':'Chest','gloves':'Hands','leggings':'Legs','boots':'Feet','breather':'Breather'}
WEAPONS={'w11':'Weapon set 1 · Main hand','w12':'Weapon set 1 · Off hand','w21':'Weapon set 2 · Main hand','w22':'Weapon set 2 · Off hand','w31':'Aquatic 1','w32':'Aquatic 2'}
TRINKETS={'amulet':'Amulet','ring1':'Ring 1','ring2':'Ring 2','earring1':'Accessory 1','earring2':'Accessory 2','back':'Back'}

def normalize_url(url):
    p=urllib.parse.urlsplit(url)
    if 'gw2skills.net' not in p.netloc.lower(): raise ValueError('not a gw2skills.net URL')
    return urllib.parse.urlunsplit(('https','en.gw2skills.net','/editor/',p.query,''))

def fetch_url(url, accept='text/html,application/xhtml+xml'):
    req=urllib.request.Request(url,headers={'User-Agent':GW2SYNC_AGENT,'Referer':'https://en.gw2skills.net/','Accept':accept,'Accept-Language':'en-US,en;q=0.9','Cache-Control':'no-cache'})
    with urllib.request.urlopen(req,timeout=30) as r: return r.read().decode('utf-8','replace')

def fetch(url): return fetch_url(normalize_url(url))

def gw2_api(path):
    return json.loads(fetch_url('https://api.guildwars2.com/v2/'+path,'application/json'))

def sync_class_icons():
    """Cache profession/specialization icons locally so homepage rendering has no external dependency."""
    CLASS_ASSETS.mkdir(parents=True,exist_ok=True)
    icons={'professions':{},'specializations':{}}
    rows=[('professions',gw2_api('professions?ids=all')),('specializations',gw2_api('specializations?ids=all'))]
    for kind,items in rows:
        for item in items:
            name=str(item.get('name') or item.get('id') or '').strip().lower()
            if not name: continue
            url=(item.get('icon_big') or item.get('profession_icon_big') or item.get('profession_icon') or item.get('icon') or '')
            if not url: continue
            slug=re.sub(r'[^a-z0-9]+','-',name).strip('-')
            suffix=Path(urllib.parse.urlsplit(url).path).suffix.lower()
            if suffix not in ('.png','.jpg','.jpeg','.webp'): suffix='.png'
            target=CLASS_ASSETS/f'{kind[:-1]}-{slug}{suffix}'
            if not target.exists():
                req=urllib.request.Request(url,headers={'User-Agent':GW2SYNC_AGENT,'Accept':'image/*'})
                with urllib.request.urlopen(req,timeout=30) as r: target.write_bytes(r.read())
            icons[kind][name]=target.relative_to(ROOT).as_posix()
    CLASS_ICONS.write_text(json.dumps(icons,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(f'GW2 class icons: {len(icons["professions"])} professions, {len(icons["specializations"])} specializations cached locally')

# Weapon type names as the official API spells them -> file slug. Basic-rarity weapons of one
# type all share a single skin, which is the icon shown on the wiki's "Basic weapons" page.
WEAPON_API_TYPES={'Axe':'axe','Dagger':'dagger','Focus':'focus','Greatsword':'greatsword','Hammer':'hammer',
    'Harpoon':'harpoon','LongBow':'longbow','Mace':'mace','Pistol':'pistol','Rifle':'rifle','Scepter':'scepter',
    'Shield':'shield','ShortBow':'shortbow','Speargun':'speargun','Spear':'spear','Staff':'staff','Sword':'sword',
    'Torch':'torch','Trident':'trident','Warhorn':'warhorn'}

def sync_weapon_icons():
    """Download one basic-rarity icon per weapon type into assets/gw2/weapons. Skipped once all exist."""
    try: have=json.loads(WEAPON_ICONS.read_text(encoding='utf-8'))
    except Exception: have={}
    have={k:v for k,v in have.items() if (ROOT/v).exists()}
    missing={t:slug for t,slug in WEAPON_API_TYPES.items() if slug not in have}
    if not missing:
        print('Weapon icons: all cached'); return
    print(f'Weapon icons: looking for {len(missing)} type(s)')
    best={}  # type -> (priority, icon url); Basic first, then Fine as a fallback
    try:
        ids=gw2_api('items'); pages=(len(ids)+199)//200
        def fetch_page(page): return gw2_api(f'items?page={page}&page_size=200')
        with ThreadPoolExecutor(max_workers=10) as pool:
            for fut in as_completed([pool.submit(fetch_page,p) for p in range(pages)]):
                try: rows=fut.result()
                except Exception as e: print(f'WARN item page failed: {e}'); continue
                for item in rows:
                    if item.get('type')!='Weapon' or not item.get('icon'): continue
                    t=(item.get('details') or {}).get('type')
                    if t not in missing: continue
                    prio={'Basic':0,'Fine':1}.get(item.get('rarity'))
                    if prio is None: continue
                    if t not in best or prio<best[t][0]: best[t]=(prio,item['icon'])
    except Exception as e:
        print('WARN weapon icon lookup failed:',e)
    WEAPON_ASSETS.mkdir(parents=True,exist_ok=True)
    for t,(prio,url) in best.items():
        slug=missing[t]; target=WEAPON_ASSETS/f'{slug}.png'
        try:
            if not target.exists():
                req=urllib.request.Request(url,headers={'User-Agent':GW2SYNC_AGENT,'Accept':'image/*'})
                with urllib.request.urlopen(req,timeout=30) as r: target.write_bytes(r.read())
            have[slug]=target.relative_to(ROOT).as_posix()
        except Exception as e: print(f'WARN icon download failed for {t}: {e}')
    WEAPON_ICONS.write_text(json.dumps(dict(sorted(have.items())),indent=2)+'\n',encoding='utf-8')
    print(f'Weapon icons: {len(have)}/{len(WEAPON_API_TYPES)} available; no icon for: '+(', '.join(s for s in WEAPON_API_TYPES.values() if s not in have) or 'none'))


def load_item_cache():
    try:
        raw=json.loads(ITEM_CACHE.read_text(encoding='utf-8'))
        return raw if isinstance(raw,dict) else {}
    except Exception:
        return {}

def save_item_cache(cache):
    ITEM_CACHE.parent.mkdir(parents=True,exist_ok=True)
    ITEM_CACHE.write_text(json.dumps(cache,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')

def api_json_url(url,timeout=30):
    return json.loads(fetch_url(url,'application/json'))

def download_icon(item_id,url):
    if not item_id or not url:return ''
    ITEM_ASSETS.mkdir(parents=True,exist_ok=True)
    suffix=Path(urllib.parse.urlsplit(url).path).suffix.lower()
    if suffix not in ('.png','.jpg','.jpeg','.webp'):suffix='.png'
    target=ITEM_ASSETS/f'{item_id}{suffix}'
    if not target.exists():
        req=urllib.request.Request(url,headers={'User-Agent':GW2SYNC_AGENT,'Accept':'image/*'})
        with urllib.request.urlopen(req,timeout=30) as r: target.write_bytes(r.read())
    return target.relative_to(ROOT).as_posix()

def resolve_official_items(names):
    """Resolve item names once, persist metadata, and store icons locally.

    GW2 has no public item-name search endpoint. Unknown names therefore require one
    catalogue pass, but pages are fetched concurrently. Once a name is cached,
    future syncs make no catalogue request for it. Existing local icons are never
    downloaded again.
    """
    wanted={str(n).strip() for n in names if n and str(n).strip()}
    cache=load_item_cache()
    found={name:cache[name] for name in wanted if name in cache}
    missing=wanted-set(found)
    print(f'GW2 item cache: {len(found)} hit(s), {len(missing)} new name(s)')

    if missing:
        try:
            
            
            ids=gw2_api('items')
            pages=(len(ids)+199)//200
            def fetch_page(page):
                return gw2_api(f'items?page={page}&page_size=200')
            with ThreadPoolExecutor(max_workers=10) as pool:
                futures={pool.submit(fetch_page,p):p for p in range(pages)}
                for fut in as_completed(futures):
                    try: rows=fut.result()
                    except Exception as e:
                        print(f'WARN item page {futures[fut]} failed: {e}'); continue
                    for item in rows:
                        name=item.get('name','')
                        if name in missing:
                            meta={'id':item.get('id'),'name':name,'icon':item.get('icon',''),'type':item.get('type',''),'details':item.get('details') or {}}
                            found[name]=meta; cache[name]=meta; missing.discard(name)
                    if not missing:
                        for f in futures:
                            if not f.done(): f.cancel()
                        break
        except Exception as e:
            print('WARN official item resolution failed:',e)

    
    for name,meta in list(found.items()):
        try:
            local=meta.get('local_icon','')
            if local and (ROOT/local).exists():
                pass
            elif meta.get('icon') and meta.get('id'):
                meta['local_icon']=download_icon(meta['id'],meta['icon'])
            cache[name]=meta
        except Exception as e:
            print(f'WARN icon download failed for {name}: {e}')
    save_item_cache(cache)
    print(f'Official GW2 items: resolved {len(found)}/{len(wanted)} names; local icons cached in assets/gw2/items')
    return found

def variants(text):
    seen=set(); queue=[text]
    for _ in range(4):
        nxt=[]
        for value in queue:
            if value in seen: continue
            seen.add(value); yield value
            transforms=[html.unescape(value),urllib.parse.unquote(value),value.replace('\\u0026','&').replace('\\u005b','[').replace('\\u005d',']').replace('\\/','/').replace('\\u003d','=').replace('\\u002b','+')]
            nxt.extend(x for x in transforms if x!=value)
        queue=nxt

def as_build_code(token):
    token=token.strip().replace(' ','')
    if token.startswith('&'): token=token[1:]
    token=token.replace('-','+').replace('_','/'); token += '='*((4-len(token)%4)%4)
    try: raw=base64.b64decode(token,validate=True)
    except Exception: return None
    if len(raw)<20 or raw[0]!=0x0d: return None
    return '[&'+base64.b64encode(raw).decode('ascii')+']'

def extract_code(document):
    for text in variants(document):
        for m in BRACKETED.finditer(text):
            code=as_build_code(m.group(1))
            if code:return code
        for m in B64.finditer(text):
            code=as_build_code(m.group(1))
            if code:return code
    return None

def extract_preload(document):
    dbm=re.search(r'dbid\s*:\s*(\d+)',document)
    marker='new BuildEditor('; pos=document.find(marker)
    if not dbm or pos<0: return None,None
    depth=0; start=end=-1; quote=None; esc=False
    for i in range(pos+len(marker),len(document)):
        c=document[i]
        if quote:
            if esc: esc=False
            elif c=='\\': esc=True
            elif c==quote: quote=None
            continue
        if c in "'\"`": quote=c; continue
        if c=='{':
            if depth==0:start=i
            depth+=1
        elif c=='}' and depth:
            depth-=1
            if depth==0:end=i+1;break
    if start<0 or end<0:return None,dbm.group(1)
    literal=document[start:end]
    js="""const vm=require('vm');let s='';process.stdin.on('data',c=>s+=c);process.stdin.on('end',()=>{try{const c=vm.runInNewContext('('+s+')',{SI:undefined},{timeout:2000});process.stdout.write(JSON.stringify(c.preload||null));}catch(e){process.stderr.write(e.message);process.exit(2)}});"""
    p=subprocess.run(['node','-e',js],input=literal,text=True,capture_output=True,timeout=8)
    if p.returncode!=0: raise RuntimeError('could not parse GW2Skills preload: '+p.stderr[:180])
    return json.loads(p.stdout),dbm.group(1)

def table_map(table):
    if not table:return ({}, {})
    desc=table.get('desc',[]); ididx=desc.index('id') if 'id' in desc else 0
    return ({row[ididx]:row for row in table.get('rows',[])}, {x:i for i,x in enumerate(desc)})

def equipment_from(preload,db,profession=""):
    profession=str(profession or "").strip().lower()
    eq=(preload or {}).get('equipment') or {}
    profiles,pidx=table_map(db.get('profile')); ptypes,ptidx=table_map(db.get('prfltype'))
    upgrades,uidx=table_map(db.get('upgrade')); buffs,bidx=table_map(db.get('buff'))
    def stat(pid):
        row=profiles.get(pid)
        if not row:return ''
        pcol=pidx.get('profile'); pt=ptypes.get(row[pcol]) if pcol is not None else None
        return str(pt[ptidx['name']]) if pt and 'name' in ptidx else ''
    def upgrade(uid):
        if not uid:return ''
        row=upgrades.get(uid)
        if not row or 'name' not in uidx:return ''
        name=str(row[uidx['name']] or ''); typ=row[uidx['type']] if 'type' in uidx else None
        if typ==2 and name and not name.lower().startswith('superior rune'): name='Superior Rune of '+name
        elif typ==1 and name and not name.lower().startswith('superior sigil'): name='Superior Sigil of '+name
        return name
    def buff(bid):
        row=buffs.get(bid); return str(row[bidx['name']] or '') if row and 'name' in bidx else ''
    def first(x,default=None): return x[0] if isinstance(x,list) and x else default

    
    
    
    
    weapon_labels={
        'axe':'Axe','dagger':'Dagger','focus':'Focus','greatsword':'Greatsword',
        'hammer':'Hammer','longbow':'Longbow','mace':'Mace','pistol':'Pistol',
        'rifle':'Rifle','scepter':'Scepter','shield':'Shield','shortbow':'Shortbow',
        'spear':'Spear','landspear':'Spear','staff':'Staff','sword':'Sword',
        'torch':'Torch','warhorn':'Warhorn','harpoon_gun':'Harpoon Gun',
        'harpoongun':'Harpoon Gun','harpoon':'Harpoon Gun','speargun':'Harpoon Gun',
        'trident':'Trident'
    }
    weapon_table=db.get('weapon') or {}
    wdesc=weapon_table.get('desc') or []
    wid_i=wdesc.index('id') if 'id' in wdesc else -1
    wkey_i=wdesc.index('key') if 'key' in wdesc else -1
    wtype_i=wdesc.index('type') if 'type' in wdesc else -1
    weapon_db={}
    if wid_i >= 0 and wkey_i >= 0:
        for row in weapon_table.get('rows') or []:
            if not isinstance(row,list) or len(row) <= max(wid_i,wkey_i): continue
            key=str(row[wkey_i] or '').strip().lower()
            typ=row[wtype_i] if wtype_i >= 0 and len(row)>wtype_i else None
            weapon_db[row[wid_i]]={'key':key,'type':typ,'name':weapon_labels.get(key, key.replace('_',' ').title())}

    preload_weapon_ids=(preload or {}).get('weapon') or []
    weapon_slot_keys=['w11','w12','w21','w22','w31','w32']
    weapon_types={}
    weapon_kinds={}
    for i,weapon_id in enumerate(preload_weapon_ids):
        if i >= len(weapon_slot_keys) or not weapon_id: continue
        meta=weapon_db.get(weapon_id)
        if not meta: continue
        slot=weapon_slot_keys[i]
        is_offhand=slot in ('w12','w22')
        is_aquatic=slot in ('w31','w32')
        typ=meta.get('type')
        
        
        
        if is_aquatic and typ != 3: continue
        if not is_aquatic and typ == 3: continue
        if is_offhand and typ == 2: continue
        if not is_offhand and not is_aquatic and typ == 0: continue
        weapon_types[slot]=meta['name']
        weapon_kinds[slot]=typ

    def piece_data(piece,kind):
        if not piece:return None
        item=piece.get('item') or []; out={'stat':stat(first(item))}
        ups=piece.get('up') or []; inf=piece.get('inf') or []
        if kind=='armor': out['rune']=upgrade(first(first(ups,[])))
        if kind=='weapon':
            out['sigils']=[upgrade(first(x)) for x in ups if first(x)]
            
        out['infusions']=[upgrade(x) for x in inf if x]
        return {k:v for k,v in out.items() if v not in ('',[],None)}
    
    
    
    
    aquatic_by_profession={
        'guardian':['Spear','Trident'],
        'warrior':['Harpoon Gun','Spear'],
        'revenant':['Spear','Trident'],
        'engineer':['Harpoon Gun'],
        'ranger':['Harpoon Gun','Spear'],
        'thief':['Harpoon Gun','Spear'],
        'elementalist':['Trident'],
        'mesmer':['Spear','Trident'],
        'necromancer':['Spear','Trident'],
    }
    aquatic=aquatic_by_profession.get(profession,[])
    if aquatic:
        weapon_types['w31']=aquatic[0]
        if len(aquatic)>1: weapon_types['w32']=aquatic[1]

    result={'armor':[],'weapons':[],'trinkets':[]}
    for key,label in ARMOR.items():
        d=piece_data((eq.get('armor') or {}).get(key),'armor')
        if d: result['armor'].append({'slot':label,**d})
    for key,label in WEAPONS.items():
        
        
        
        if key=='w12' and weapon_kinds.get('w11')==2: continue
        if key=='w22' and weapon_kinds.get('w21')==2: continue
        
        if key=='w32' and len(aquatic)<2: continue
        d=piece_data((eq.get('weapon') or {}).get(key),'weapon')
        # An empty main hand can retain stale sigils/infusions in GW2Skills.
        # Do not interpret those upgrades as an equipped weapon.
        if key in ('w11', 'w21') and not weapon_types.get(key):
            offhand_key = 'w12' if key == 'w11' else 'w22'
            if weapon_types.get(offhand_key):
                d = {'weaponType': 'Keep Empty', 'empty': True}
        # GW2Skills repeats the complete weapon-set sigil pair on the main hand.
        # When an offhand is equipped, only the first sigil belongs to the main hand;
        # the second belongs to the offhand (which is stored separately).
        if d and key in ('w11','w21') and weapon_kinds.get(key)!=2:
            offhand_key='w12' if key=='w11' else 'w22'
            if weapon_types.get(offhand_key) and len(d.get('sigils') or [])>1:
                d['sigils']=d['sigils'][:1]
        if d:
            if weapon_types.get(key): d['weaponType']=weapon_types[key]
            else: print(f'WARN weapon type unresolved for {key}; slot data kept without guessing')
            result['weapons'].append({'slot':label,**d})
    for key,label in TRINKETS.items():
        d=piece_data((eq.get('trinket') or {}).get(key),'trinket')
        if d: result['trinkets'].append({'slot':label,**d})
    result['food']=buff((eq.get('buff') or {}).get('food'))
    result['utility']=buff((eq.get('buff') or {}).get('utility'))
    result['relic']=upgrade(eq.get('relic'))
    result['enrichment']=upgrade(first(first(((eq.get('trinket') or {}).get('amulet') or {}).get('up') or [],[])))
    return {k:v for k,v in result.items() if v not in ('',[],None)}

def collect_item_names(eq):
    names=[]
    for group in ('armor','weapons','trinkets'):
        for x in eq.get(group,[]):
            if x.get('rune'): names.append(x['rune'])
            names += list(x.get('sigils') or []) + list(x.get('infusions') or [])
    for k in ('relic','enrichment','food','utility'):
        if eq.get(k): names.append(eq[k])
    return names

def enrich_equipment(eq,items):
    def obj(v):
        if not v:return v
        m=items.get(v)
        return {'name':v,'id':m.get('id'),'icon':m.get('local_icon') or m.get('icon',''),'type':m.get('type','')} if m else {'name':v}
    out=json.loads(json.dumps(eq))
    for group in ('armor','weapons','trinkets'):
        for x in out.get(group,[]):
            if x.get('rune'):x['rune']=obj(x['rune'])
            if x.get('sigils'):x['sigils']=[obj(v) for v in x['sigils']]
            if x.get('infusions'):x['infusions']=[obj(v) for v in x['infusions']]
    for k in ('relic','enrichment','food','utility'):
        if out.get(k):out[k]=obj(out[k])
    return out


AMALGAM_MORPH_NAMES = {1533: 'Cleanse', 1534: 'Protect', 1535: 'Thorns', 1536: 'Obliterate', 1537: 'Pierce', 1538: 'Demolish', 1539: 'Shred'}
# Official GW2 API IDs (not GW2Skills IDs); used to render morph skill icons.
AMALGAM_MORPH_API_IDS = {1533: 76798, 1534: 76959, 1535: 77163, 1536: 76806, 1538: 76927, 1539: 77103}

EVOKER_FAMILIARS = {
    25: ('Fox', 'Fire'), 27: ('Otter', 'Water'),
    29: ('Hare', 'Air'), 31: ('Toad', 'Earth'),
}

def specialization_mechanics_from(preload, db, specialization=""):
    """Resolve GW2Skills-only Evoker/Amalgam quicklink selections.

    GW2Skills' quicklink decoder does not expose these selections under stable,
    human-readable preload keys.  Resolve selected scalar IDs against DB rows
    whose metadata identifies them as Familiar/Morph content instead of guessing
    from the preload key name.
    """
    spec=str(specialization or '').strip().lower()
    if spec not in ('evoker','amalgam') or not isinstance(preload,dict): return None
    # GW2Skills encodes Amalgam's three morph selections in extra[2:5].
    # These are GW2Skills skill IDs, not official GW2 API skill IDs.
    if spec=='amalgam':
        extra=preload.get('extra') or []
        if isinstance(extra,list):
            chosen=[(slot,value) for slot,value in enumerate(extra[2:5],start=1)
                    if isinstance(value,int) and value>0]
            if chosen:
                table=(db or {}).get('skill') or {}
                desc=table.get('desc') or []
                indexed={}
                if 'id' in desc:
                    id_col=desc.index('id')
                    for row in table.get('rows') or []:
                        if isinstance(row,list) and len(row)>id_col:
                            indexed[row[id_col]]=row
                selections=[]
                for slot,skill_id in chosen:
                    row=indexed.get(skill_id)
                    # GW2Skills' database uses numeric IDs and image sprite keys;
                    # it does not supply localized skill names in this table.
                    # Keep the precise selected ID instead of inventing a name.
                    selections.append({'id':skill_id,'name':AMALGAM_MORPH_NAMES.get(skill_id, f'Morph skill #{skill_id}'),
                                       'slot':slot,'api_skill_id':AMALGAM_MORPH_API_IDS.get(skill_id),'source_path':f'extra[{slot+1}]'})
                return {'type':'morphs','selections':selections}
    # Evoker familiar choice is stored in the first GW2Skills extra slot.
    # Preserve its exact ID, even when the GW2Skills database has no usable
    # localized name/icon for the selection.
    if spec=='evoker':
        extra=preload.get('extra') or []
        if isinstance(extra,list) and extra and isinstance(extra[0],int) and extra[0]>0:
            familiar_id=extra[0]
            return {'type':'familiar','selections':[{
                'id':familiar_id,
                'name':EVOKER_FAMILIARS.get(familiar_id, (f'Familiar #{familiar_id}', ''))[0],
                'element':EVOKER_FAMILIARS.get(familiar_id, ('', ''))[1],
                'icon':f"assets/gw2/familiars/{EVOKER_FAMILIARS[familiar_id][0].lower()}.svg" if familiar_id in EVOKER_FAMILIARS else None,
                'source_path':'extra[0]'
            }]}
    needle='familiar' if spec=='evoker' else 'morph' 

    
    scalars=[]
    def walk(v,path=''):
        if isinstance(v,dict):
            for k,x in v.items(): walk(x, f'{path}.{k}' if path else str(k))
        elif isinstance(v,list):
            for i,x in enumerate(v): walk(x, f'{path}[{i}]')
        elif isinstance(v,(str,int,float)) and not isinstance(v,bool):
            if v not in ('',0,'0',-1,'-1',None): scalars.append((path,v))
    walk(preload)

    
    
    
    candidates={}
    for tn,table in (db or {}).items():
        if not isinstance(table,dict): continue
        desc=table.get('desc') or []
        if 'id' not in desc: continue
        ii=desc.index('id')
        table_hint=needle in str(tn).lower() or any(needle in str(x).lower() for x in desc)
        for row in table.get('rows') or []:
            if not isinstance(row,list) or len(row)<=ii: continue
            text=' '.join(str(x) for x in row if isinstance(x,str)).lower()
            if not table_hint and needle not in text: continue
            rid=row[ii]
            
            name=None
            for field in ('name','title','key','skill_name','label'):
                if field in desc:
                    j=desc.index(field)
                    if j<len(row) and row[j] not in (None,''): name=str(row[j]); break
            if not name:
                texts=[str(x) for x in row if isinstance(x,str) and x and needle not in x.lower()]
                name=texts[0] if texts else str(rid)
            candidates.setdefault(str(rid), {'id':rid,'name':name.replace('_',' ').strip(),'source_table':tn})

    
    
    picked=[]; seen=set()
    for path,v in scalars:
        key=str(v)
        if key in candidates and key not in seen:
            item=dict(candidates[key]); item['source_path']=path
            picked.append(item); seen.add(key)

    
    
    if not picked:
        def named(v,path=''):
            out=[]
            if isinstance(v,dict):
                for k,x in v.items():
                    p=f'{path}.{k}' if path else str(k)
                    if needle in str(k).lower(): out.append((p,x))
                    out.extend(named(x,p))
            elif isinstance(v,list):
                for i,x in enumerate(v): out.extend(named(x,f'{path}[{i}]'))
            return out
        for path,v in named(preload):
            vals=v if isinstance(v,list) else [v]
            for x in vals:
                if isinstance(x,str) and x.strip() and not x.strip().isdigit():
                    key=x.strip()
                    if key not in seen: picked.append({'id':key,'name':key.replace('_',' ').title(),'source_path':path}); seen.add(key)

    if not picked:return None
    limit=1 if spec=='evoker' else 3
    return {'type':'familiar' if spec=='evoker' else 'morphs','selections':picked[:limit]}

CHANGELOG=ROOT/'data'/'build-changelogs.json'
# (state key prefix, file). Keys are "<source>:<build id>" everywhere, because the
# same id can exist in more than one list (e.g. support-troubadour in zerg and roaming).
BUILD_SOURCES=[('zerg',BUILDS),('roaming',ROAMING),('guildies',GUILDIES)]
PROF_BY_CODE={1:'Guardian',2:'Warrior',3:'Engineer',4:'Ranger',5:'Thief',6:'Elementalist',7:'Mesmer',8:'Necromancer',9:'Revenant'}
LEGENDS={1:'Dragon Stance',2:'Assassin Stance',3:'Dwarf Stance',4:'Demon Stance',5:'Renegade Stance',6:'Centaur Stance',7:'Alliance Stance',8:'Entity Stance'}
# Plain text fields that are worth showing in the history. The GW2Skills link and the
# updated date are bookkeeping, not changes a player cares about.
TEXT_FIELDS={'name':'Build name','specialization':'Specialization','notes':'Notes'}
_api_cache={}

def api_cached(path):
    if path not in _api_cache: _api_cache[path]=gw2_api(path)
    return _api_cache[path]

def decode_template(code):
    raw=base64.b64decode(code.strip('[]&').replace('-','+').replace('_','/')+'==')
    if not raw or raw[0]!=13: raise ValueError('not a build template')
    out={'profession':PROF_BY_CODE.get(raw[1],''),'specs':[],'palettes':[],'pets':[],'legends':[]}
    o=2
    for _ in range(3):
        bits=raw[o+1]; out['specs'].append({'id':raw[o],'choices':[bits&3,(bits>>2)&3,(bits>>4)&3]}); o+=2
    for _ in range(10):
        out['palettes'].append(raw[o]|(raw[o+1]<<8)); o+=2
    if out['profession']=='Ranger': out['pets']=list(raw[o:o+4])
    if out['profession']=='Revenant': out['legends']=list(raw[o:o+4])
    return out

def build_overview(code):
    """Trait / skill / pet / legend names for a template, resolved through the official API."""
    d=decode_template(code)
    ids=','.join(str(x['id']) for x in d['specs'] if x['id'])
    specs={x['id']:x for x in api_cached(f'specializations?ids={ids}')} if ids else {}
    trait_ids=[]
    for sp in d['specs']:
        spec=specs.get(sp['id'])
        if not spec: continue
        for tier,choice in enumerate(sp['choices']):
            if choice: trait_ids.append(spec['major_traits'][tier*3+choice-1])
    traits={x['id']:x['name'] for x in api_cached('traits?ids='+','.join(map(str,trait_ids)))} if trait_ids else {}
    prof=api_cached(f"professions/{d['profession']}?v=latest")
    by_palette={p:i for p,i in prof.get('skills_by_palette',[])}
    skill_ids=[by_palette.get(d['palettes'][i]) for i in (0,2,4,6,8)]
    names={x['id']:x['name'] for x in api_cached('skills?ids='+','.join(str(i) for i in skill_ids if i))} if any(skill_ids) else {}
    ov={'traits':[],'skills':[]}
    for sp in d['specs']:
        spec=specs.get(sp['id'])
        if not spec: continue
        picks=[traits.get(spec['major_traits'][t*3+c-1],'?') if c else 'none' for t,c in enumerate(sp['choices'])]
        ov['traits'].append({'spec':spec['name'],'picks':picks})
    labels=['Heal','Utility 1','Utility 2','Utility 3','Elite']
    for label,sid in zip(labels,skill_ids):
        if sid: ov['skills'].append({'slot':label,'name':names.get(sid,f'Skill {sid}')})
    if d['profession']=='Ranger' and any(d['pets']):
        pet_ids=sorted({x for x in d['pets'] if x})
        pets={x['id']:x['name'] for x in api_cached('pets?ids='+','.join(map(str,pet_ids)))}
        ov['pets']={'land':[pets.get(x,f'Pet {x}') for x in d['pets'][:2] if x],'water':[pets.get(x,f'Pet {x}') for x in d['pets'][2:] if x]}
    if d['profession']=='Revenant' and any(d['legends']):
        ov['legends']={'land':[LEGENDS.get(x,f'Legend {x}') for x in d['legends'][:2] if x],'water':[LEGENDS.get(x,f'Legend {x}') for x in d['legends'][2:] if x]}
    return ov

def _name(v): return v.get('name','') if isinstance(v,dict) else (v or '')

def _counted(values):
    order=[]; counts={}
    for v in values:
        n=_name(v)
        if not n: continue
        if n not in counts: order.append(n); counts[n]=0
        counts[n]+=1
    return ', '.join(f'{counts[n]}x {n}' if counts[n]>1 else n for n in order)

def readable_content(entry):
    """Flat {label: text} view of everything a player can see on the build page.
    This is what the changelog compares, so the history reads in game terms."""
    c={}
    ov=entry.get('overview') or {}
    for t in ov.get('traits',[]): c[f"Traits | {t['spec']}"]=' / '.join(t['picks'])
    for s in ov.get('skills',[]): c[f"Skills | {s['slot']}"]=s['name']
    for k,label in (('pets','Pets'),('legends','Legends')):
        for water,wl in (('land','land'),('water','aquatic')):
            vals=(ov.get(k) or {}).get(water)
            if vals: c[f'{label} | {wl.capitalize()}']=', '.join(vals)
    mech=entry.get('mechanics') or {}
    if mech.get('selections'):
        c['Skills | '+('Familiar' if mech.get('type')=='familiar' else 'Morphs')]=', '.join(_name(x) or str(x.get('id')) for x in mech['selections'])
    eq=entry.get('equipment') or {}
    for x in eq.get('armor',[]):
        c[f"Armor | {x['slot']} | Stats"]=x.get('stat','')
        c[f"Armor | {x['slot']} | Rune"]=_name(x.get('rune'))
        c[f"Armor | {x['slot']} | Infusions"]=_counted(x.get('infusions',[]))
    for x in eq.get('weapons',[]):
        c[f"Weapons | {x['slot']} | Weapon"]=x.get('weaponType','')
        c[f"Weapons | {x['slot']} | Stats"]=x.get('stat','')
        c[f"Weapons | {x['slot']} | Sigils"]=' + '.join(_name(v) for v in x.get('sigils',[]))
        c[f"Weapons | {x['slot']} | Infusions"]=_counted(x.get('infusions',[]))
    for x in eq.get('trinkets',[]):
        c[f"Trinkets | {x['slot']} | Stats"]=x.get('stat','')
        c[f"Trinkets | {x['slot']} | Infusions"]=_counted(x.get('infusions',[]))
    for k,label in (('relic','Relic'),('enrichment','Enrichment'),('food','Food'),('utility','Utility')):
        if eq.get(k): c[f'Other | {label}']=_name(eq[k])
    return {k:v for k,v in c.items() if v}

def _slot_label(area,slots):
    if area=='Armor' and len(slots)==6: return 'All armor'
    if area=='Weapons':
        # "Weapon set 1 \u00b7 Main hand" + "Weapon set 1 \u00b7 Off hand" -> "Weapon set 1 \u00b7 Main hand & Off hand"
        sets={}
        for sl in slots:
            head,_,tail=sl.partition(' \u00b7 ')
            sets.setdefault(head,[]).append(tail)
        return ', '.join(h+(' \u00b7 '+' & '.join(t) if all(t) else '') for h,t in sets.items())
    return ', '.join(slots)

def diff_content(old,new):
    out=[]; grouped={}
    for key in sorted(set(old)|set(new)):
        before,after=old.get(key,'') or 'none',new.get(key,'') or 'none'
        if before==after: continue
        parts=key.split(' | ')
        area=parts[0]
        if area in ('Armor','Weapons','Trinkets'):
            grouped.setdefault((area,{'Rune':'runes','Weapon':'type'}.get(parts[2],parts[2]).lower(),before,after),[]).append(parts[1])
        elif area=='Traits': out.append({'field':f'{parts[1]} traits','before':before,'after':after})
        elif area=='Skills': out.append({'field':parts[1] if parts[1] in ('Familiar','Morphs') else f'{parts[1]} skill','before':before,'after':after})
        elif area in ('Pets','Legends'): out.append({'field':f'{parts[1]} {area.lower()}','before':before,'after':after})
        else: out.append({'field':parts[1],'before':before,'after':after})
    for (area,attr,before,after),slots in grouped.items():
        out.append({'field':f'{_slot_label(area,slots)} {attr}','before':before,'after':after})
    return out

def current_builds():
    cur={}
    for src,path in BUILD_SOURCES:
        if not path.exists(): continue
        for build in json.loads(path.read_text(encoding='utf-8')):
            if build.get('id'): cur[f"{src}:{build['id']}"]=build
    return cur

def update_build_changelogs(result):
    """Record what changed on each build since the last sync, in plain build terms
    (traits, skills, gear), and stamp the build's updated date when something did."""
    try:
        state=json.loads(CHANGELOG.read_text(encoding='utf-8'))
        if not isinstance(state,dict): state={}
    except (OSError,ValueError): state={}
    snapshots=state.get('snapshots') if isinstance(state.get('snapshots'),dict) else {}
    history=state.get('history') if isinstance(state.get('history'),dict) else {}
    today=time.strftime('%Y-%m-%d',time.gmtime())
    current=current_builds()
    stamped={}
    changed=0
    for key,build in current.items():
        entry=result.get(key)
        content=readable_content(entry) if entry else None
        prev=snapshots.get(key) or {}
        # Text fields written by hand in the json files.
        text={f:str(build.get(f) or '').strip() for f in TEXT_FIELDS}
        changes=[]
        if prev:
            for f,label in TEXT_FIELDS.items():
                if prev.get('text',{}).get(f,text[f])!=text[f]:
                    changes.append({'field':label,'before':prev['text'][f] or 'none','after':text[f] or 'none'})
            # content is None when the sync could not reach GW2Skills; keep the old snapshot then.
            if content is not None and prev.get('content') is not None:
                before=prev['content']
                if not any(k.startswith('Traits | ') for k in before):
                    # Snapshot predates trait/skill tracking: set that part as the baseline instead of
                    # reporting every trait as new.
                    skip=('Traits | ','Pets | ','Legends | ','Skills | Heal','Skills | Utility','Skills | Elite')
                    content_cmp={k:v for k,v in content.items() if not k.startswith(skip)}
                else: content_cmp=content
                changes+=diff_content(before,content_cmp)
        if changes:
            history.setdefault(key,[]).append({'date':today,'changes':changes})
            history[key]=history[key][-30:]
            stamped[key]=today
            changed+=1
        snapshots[key]={'text':text,'content':content if content is not None else prev.get('content')}
    snapshots={k:v for k,v in snapshots.items() if k in current}
    history={k:v for k,v in history.items() if k in current and v}
    CHANGELOG.write_text(json.dumps({'schema_version':2,'snapshots':snapshots,'history':history},indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    for src,path in BUILD_SOURCES:
        if not path.exists(): continue
        rows=json.loads(path.read_text(encoding='utf-8'))
        touched=False
        for b in rows:
            d=stamped.get(f"{src}:{b.get('id')}")
            if d and b.get('updated')!=d: b['updated']=d; touched=True
        if touched: path.write_text(json.dumps(rows,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(f'Build changelogs: {changed} build(s) changed; tracking {len(current)}')

def main():
    builds=[]
    for src,path in BUILD_SOURCES:
        if path.exists():
            for row in json.loads(path.read_text(encoding='utf-8')):
                builds.append({**row,'_key':f"{src}:{row.get('id')}"})
    try: old=json.loads(OUT.read_text(encoding='utf-8'))
    except Exception: old={}
    result={}; failures=[]; dbcache={}; mech_debug={}
    for b in builds:
        bid=b['_key']; url=b.get('gw2skills','')
        if not b.get('id') or 'gw2skills.net' not in url.lower():continue
        try:
            doc=fetch(url); preload,dbid=extract_preload(doc)
            code=as_build_code((preload or {}).get('chatlink','')) or extract_code(doc)
            if not code: raise RuntimeError(f'no valid build-template payload found in {len(doc)} bytes')
            entry={'chat_code':code,'source':url}
            try: entry['overview']=build_overview(code)
            except Exception as e:
                print(f'WARN {bid}: could not resolve trait/skill names ({e})')
                if (old.get(bid) or {}).get('overview'): entry['overview']=old[bid]['overview']
            if preload and dbid:
                if dbid not in dbcache: dbcache[dbid]=json.loads(fetch_url(f'https://en.gw2skills.net/ajax/db/en.{dbid}.json','application/json'))
                eq=equipment_from(preload,dbcache[dbid],b.get('profession',''))
                if eq: entry['equipment']=eq
                mechanics=specialization_mechanics_from(preload,dbcache[dbid],b.get('specialization',''))
                if mechanics: entry['mechanics']=mechanics
                
                
                
                spec=str(b.get('specialization','')).strip().lower()
                if spec in ('evoker','amalgam'):
                    def compact(v, depth=0):
                        if depth > 5: return '<depth>'
                        if isinstance(v,dict): return {str(k):compact(x,depth+1) for k,x in v.items()}
                        if isinstance(v,list): return [compact(x,depth+1) for x in v[:40]]
                        if isinstance(v,(str,int,float,bool)) or v is None: return v
                        return str(v)
                    db=dbcache[dbid]
                    hints={}
                    
                    
                    
                    
                    extra_ids={x for x in ((preload or {}).get('extra') or []) if isinstance(x,int) and x>0}
                    for tn,t in db.items():
                        if not isinstance(t,dict): continue
                        desc=t.get('desc') or []
                        rows=t.get('rows') or []
                        matched=[]
                        for row in rows:
                            if not isinstance(row,list): continue
                            
                            
                            if any(isinstance(v,int) and v in extra_ids for v in row):
                                matched.append(row)
                        table_text=(str(tn)+' '+' '.join(map(str,desc))).lower()
                        schema_relevant=any(q in table_text for q in ('skill','familiar','morph','special','profession','rule'))
                        if matched or schema_relevant:
                            hints[tn]={
                                'desc':desc,
                                'matched_rows':matched[:80],
                                'sample_rows':rows[:12] if schema_relevant else []
                            }
                    mech_debug[bid]={
                        'specialization':spec,
                        'quicklink':normalize_url(url).split('?',1)[-1],
                        'selected_extra_ids':sorted(extra_ids),
                        'preload':compact(preload),
                        'db_tables':compact(hints)
                    }
            result[bid]=entry
            print(f"OK {bid}: build + {'equipment' if entry.get('equipment') else 'no equipment'}")
        except Exception as e:
            if bid in old and old[bid].get('chat_code'):
                result[bid]=old[bid]; print(f'KEEP {bid}: {e}')
            else: failures.append(f'{bid}: {e}'); print(f'ERROR {bid}: {e}')
        time.sleep(.15)
    
    names=[]
    for entry in result.values(): names += collect_item_names(entry.get('equipment') or {})
    item_meta=resolve_official_items(names)
    for entry in result.values():
        if entry.get('equipment'): entry['equipment']=enrich_equipment(entry['equipment'],item_meta)
    
    sync_class_icons()
    sync_weapon_icons()
    update_build_changelogs(result)
    OUT.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    MECH_DEBUG.write_text(json.dumps(mech_debug,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(f'Mechanic debug snapshot: {MECH_DEBUG.relative_to(ROOT)} ({len(mech_debug)} build(s))')
    if failures:
        print('\nGW2Skills sync failed:'); [print(' -',x) for x in failures]; raise SystemExit(1)
    print(f'\nSynced {len(result)} GW2Skills builds.')
if __name__=='__main__':main()
