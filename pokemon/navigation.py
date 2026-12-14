"""Shared UI pages and basic-supply badge requirements."""
MENU_PAGES=(
    ('Journey',(('party','Party','👥'),('collection','Collection','📦'),('pokedex','Pokedex','📕'),('bag','Bag','🎒'),('research','Research','📋'))),
    ('Challenges',(('gym','Gyms','🎖️'),('league','League','🏆'),('achievements','Goals','🏆'),('profile','Profile','🪪'))),
    ('Services',(('mart','Mart','🛒'),('trade','Trade','🔄'),('daycare','Day Care','🥚'),('commands','Commands','📖'))),
)
MART_DEPARTMENTS={'supplies':'Supplies','evolution':'Evolution','held':'Held Items','berries':'Berries','machines':'TMs & HMs','tutors':'Tutors & Relearning'}
MART_PAGE_SIZE=8

def menu_page(page):return max(0,min(len(MENU_PAGES)-1,int(page)))

def mart_department(key):
    if key in {'poke_ball','great_ball','ultra_ball','potion','revive'}:return 'supplies'
    if key.endswith('_stone'):return 'evolution'
    if key.endswith('_berry'):return 'berries'
    if key.startswith(('tm_','hm_')):return 'machines'
    if key.startswith('tutor_') or key=='heart_scale':return 'tutors'
    return 'held'

def mart_page(catalog,department='supplies',page=0,query=''):
    department=department if department in MART_DEPARTMENTS else 'supplies'
    query=' '.join(str(query).split())[:80]
    search=query.casefold().replace('_',' ').replace('-',' ')
    entries=[(key,label) for key,(label,_,_) in catalog.items() if mart_department(key)==department and (not search or search in label.casefold().replace('-',' ') or search in key.replace('_',' '))]
    pages=max(1,(len(entries)+MART_PAGE_SIZE-1)//MART_PAGE_SIZE);page=max(0,min(pages-1,int(page)))
    return entries[page*MART_PAGE_SIZE:(page+1)*MART_PAGE_SIZE],department,page,pages,query


# Supplies use the badge thresholds listed for Black/White's upper cashier.
MART_BADGE_REQUIREMENTS={'great_ball':1,'revive':3,'ultra_ball':5}

def mart_requirement(key):return MART_BADGE_REQUIREMENTS.get(key,0)
