"""Cumulative regional spawn presets, independent of global trainer ownership."""
REGIONS={'kanto':1,'johto':2,'hoenn':3,'sinnoh':4,'unova':5}
REGION_LABELS={value:key.title() for key,value in REGIONS.items()}

def region_generations(value):
    key=str(value).casefold().replace(' ','').replace('-','')
    if key=='jonto':key='johto'
    if key.isdigit():number=int(key)
    else:number=REGIONS.get(key,0)
    if number not in REGION_LABELS:raise ValueError('Choose Kanto, Johto, Hoenn, Sinnoh, or Unova (1–5).')
    return list(range(1,number+1))

def generation_selection_label(values):
    selected=sorted(set(values))
    if selected and selected==list(range(1,max(selected)+1)) and max(selected) in REGION_LABELS:return 'Through '+REGION_LABELS[max(selected)]
    return 'Custom generations '+', '.join(map(str,selected)) if selected else 'No enabled generations'
