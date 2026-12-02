"""Notation-only structure. No routine here changes performed MIDI events."""
from lingfeng.music.model import PPQ
import bisect


def contiguous(bars):
    bars=sorted(set(bars))
    return bool(bars) and bars==list(range(bars[0],bars[-1]+1))


def segment_signature(p, first, last):
    """Compare the performed notes, notation and harmonic context."""
    a,b=p.starts[first],p.starts[last]
    events=[]
    for notes in (p.notes,p.instrument_notes,p.harmony_notes(),p.drum_hits()):
        if any(n.start<a<n.end or n.start<b<n.end for n in notes):return None
        # Lyrics belong to verses. They may differ between identical performances.
        events.append(tuple(sorted((n.start-a,n.duration,n.pitch,n.velocity,n.flat) for n in notes if a<=n.start<b)))
    contexts=[]
    for c in p.contexts:
        if c.start<b and c.end>a:
            item=(max(a,c.start)-a,min(b,c.end)-a,c.tonic,c.mode)
            if contexts and contexts[-1][1]==item[0] and contexts[-1][2:]==item[2:]:contexts[-1]=(contexts[-1][0],item[1],*item[2:])
            else:contexts.append(item)
    chords=tuple((max(a,c.start)-a,min(b,c.end)-a,c.root,c.quality,c.bass,c.bass_unknown,c.flat,c.root_accidental,c.recognized,c.instrument_analysis)
                 for c in p.chords if c.start<b and c.end>a)
    measures=tuple((m.numerator,m.denominator,m.ticks,m.section_points()) for m in p.measures[first:last])
    return b-a,tuple(events),tuple(contexts),chords,measures


def same_segment(p,a,b,c,d):
    left=segment_signature(p,a,b)
    return left is not None and left==segment_signature(p,c,d) and any(left[1])


def compression_candidate(p,bars,kind='repeat'):
    if not contiguous(bars):return None
    bars=sorted(set(bars));a,z=bars[0],bars[-1]+1
    if kind=='coda':
        # A B A C -> Segno A / To Coda / B / D.S. al Coda / Coda C.
        # A, B and C must all contain at least one complete measure.
        # Prefix matches on onset fingerprints avoid quadratic full-MIDI comparisons
        # when a user selects a long, nonrepeating song.
        starts=p.starts;events=[[] for _ in bars];first_onset=None
        for track,notes in enumerate((p.notes,p.instrument_notes,p.harmony_notes(),p.drum_hits())):
            for n in notes:
                bar=bisect.bisect_right(starts,n.start)-1
                if a<=bar<z:
                    events[bar-a].append((track,n.start-starts[bar],n.duration,n.pitch,n.velocity,n.flat))
                    first_onset=bar if first_onset is None else min(first_onset,bar)
        if first_onset is None:return None
        tokens=[]
        for bar,items in zip(bars,events):
            m=p.measures[bar];ctx=p.context_at(starts[bar]);tokens.append((m.numerator,m.denominator,ctx.tonic,ctx.mode,tuple(sorted(items))))
        matches=[0]*len(tokens);left=right=0
        for i in range(1,len(tokens)):
            if i<right:matches[i]=min(right-i,matches[i-left])
            while i+matches[i]<len(tokens) and tokens[matches[i]]==tokens[i+matches[i]]:matches[i]+=1
            if i+matches[i]>right:left,right=i,i+matches[i]
        for offset in range(2,len(tokens)-1):
            maximum=min(matches[offset],offset-1,len(tokens)-offset-1)
            for size in range(maximum,first_onset-a,-1):
                repeated=a+offset
                if same_segment(p,a,a+size,repeated,repeated+size):return dict(kind=kind,start=a,first_end=a+size,hidden_start=repeated,hidden_end=repeated+size,end=z)
        return None
    if len(bars)%2:return None
    mid=a+len(bars)//2
    if kind in ('dc','dc_nr') and a!=0:return None
    if not same_segment(p,a,mid,mid,z):return None
    # A D.C./D.S. al Fine form can only end the performed piece.
    if kind!='repeat' and any(n.end>p.starts[z] for notes in (p.notes,p.instrument_notes,p.harmony_notes(),p.drum_hits()) for n in notes):return None
    return dict(kind=kind,start=a,first_end=mid,hidden_start=mid,hidden_end=z,end=z)


def compression_valid(p,item):
    try:
        a,b,c,d,z=(item[k] for k in ('start','first_end','hidden_start','hidden_end','end'))
        if not 0<=a<b<=c<d<=z<=len(p.measures):return False
        if item['kind']=='coda':return b<c and d<z and same_segment(p,a,b,c,d)
        if b!=c or d!=z:return False
        return compression_candidate(p,list(range(a,z)),item['kind'])==item
    except (KeyError,TypeError,IndexError):return False


def active_compressions(p):
    result=[]
    for item in p.notation.get('compressions',[]):
        if compression_valid(p,item) and not any(item['start']<old['end'] and old['start']<item['end'] for old in result):result.append(item)
    return result


def visible_bars(p):
    hidden={i for item in active_compressions(p) for i in range(item['hidden_start'],item['hidden_end'])}
    return [i for i in range(len(p.measures)) if i not in hidden]


def row_groups(p,use_forced=True):
    """Visible row plans; ignoring merges gives a current, unmerged baseline."""
    visible=visible_bars(p);forced=dict(p.notation.get('forced_rows',[])) if use_forced else {}
    rows=[];index=0
    while index<len(visible):
        end=forced.get(visible[index]);count=len([bar for bar in visible[index:] if bar<end]) if end else 0
        limit=count or p.notation['per_line'];bars=[]
        while index<len(visible) and len(bars)<limit:
            bar=visible[index]
            if bars and bar in forced:break
            bars.append(bar);index+=1
            if not count and p.measures[bar].break_after:break
        rows.append(dict(bars=tuple(bars),forced=bool(count)))
    return rows


def forced_row_allowed(p,bars,systems):
    return contiguous(bars) and len(bars)>1 and any(s.bars[0]==min(bars) for s in systems) and all(b in visible_bars(p) for b in bars)


def apply_forced_row(p,bars):
    a,b=min(bars),max(bars)+1
    rows=[r for r in p.notation.get('forced_rows',[]) if not (r[0]<b and a<r[1])]
    p.notation['forced_rows']=sorted(rows+[[a,b]])
    # Retain legacy row-count metadata for older files and spatial layouts.
    # Traditional layout recomputes its ratio from current visible symbols.
    fonts=[r for r in p.notation.get('forced_row_fonts',[]) if not (r[0]<b and a<r[1])]
    p.notation['forced_row_fonts']=sorted(fonts+[[a,b,p.notation['per_line']]])


def add_compression(p,bars,kind):
    candidate=compression_candidate(p,bars,kind)
    if candidate is None:raise ValueError('所选段落的音乐内容不符合该反复记号。')
    old=p.notation.get('compressions',[])
    if any(candidate['start']<c['end'] and c['start']<candidate['end'] for c in old):raise ValueError('请先展开重叠的反复段落。')
    p.notation['compressions']=old+[candidate]


def pair_candidate(p, first, second, kind='repeat'):
    """Two explicit, adjacent, equally long selections; never guess their split."""
    if not contiguous(first) or not contiguous(second):return None
    a,b=sorted(set(first)),sorted(set(second))
    if len(a)!=len(b) or a[-1]+1!=b[0]:return None
    return compression_candidate(p,a+b,kind)


def lyric_verses(p, compressions):
    """Map visible note IDs to verse rows without changing the source lyrics."""
    result={n.id:[n.lyric] for n in p.notes}
    for item in compressions:
        a,b,c,d=(p.starts[item[k]] for k in ('start','first_end','hidden_start','hidden_end'))
        hidden={(n.start-c,n.duration,n.pitch):n for n in p.notes if c<=n.start<d}
        originals=[n for n in p.notes if a<=n.start<b]
        if not any(n.lyric!=hidden[(n.start-a,n.duration,n.pitch)].lyric for n in originals):continue
        for n in originals:result[n.id]=[n.lyric,hidden[(n.start-a,n.duration,n.pitch)].lyric]
    return result


def annotation_allowed(p,kind,start,end):
    if not 0<=start<end<=p.end:return False
    notes=p.notes+p.harmony_notes();has_notes=any(n.start<end and n.end>start for n in notes)
    if kind in ('barline','double_bar','final_bar'):return end in p.starts and (kind!='final_bar' or not any(n.end>end for n in notes))
    if kind in ('segno','coda'):return start in p.starts and has_notes
    if kind in ('fine','fade'):return has_notes and not any(n.end>end for n in notes)
    if kind in ('rit','adlib'):return has_notes
    return False


def add_annotation(p,kind,start,end):
    if not annotation_allowed(p,kind,start,end):raise ValueError('该符号不适用于当前小节或拍选区。')
    items=[a for a in p.notation.get('symbols',[]) if not (a['kind']==kind and a['start']==start and a['end']==end)]
    if kind in ('barline','double_bar','final_bar'):items=[a for a in items if not (a['kind'] in ('barline','double_bar','final_bar') and a['end']==end)]
    items.append(dict(kind=kind,start=start,end=end));p.notation['symbols']=items


ANNOTATION_LABELS={'barline':'小节线','double_bar':'双小节线','final_bar':'终止线',
                   'segno':'Segno','coda':'Coda','fine':'Fine','fade':'渐弱结束',
                   'rit':'渐慢','adlib':'自由演奏','slur':'连音弧'}


def slur_notes(p,item):
    """Resolve live melody anchors; deleted notes leave an inactive annotation."""
    ids=set(item.get('note_ids',[]))
    return sorted((n for n in p.notes if n.id in ids),key=lambda n:(n.start,n.pitch,n.id))


def melody_voices(notes):
    """Stable source voice slots, disregarding only short staggered MIDI tails.

    Without explicit voice metadata, simultaneous notes occupy separate slots;
    subsequent nonoverlapping attacks reuse them in upper-to-lower order.
    This matches the score's traditional legato-tail tolerance, without Qt.
    """
    voices={};lanes=[]
    for note in sorted(notes,key=lambda n:(n.start,-n.pitch,n.id)):
        lane=len(lanes)
        for index,prior in enumerate(lanes):
            overlap=prior.end-note.start
            tail=(prior.start<note.start and 0<overlap<=PPQ//8 and
                  overlap*4<=min(prior.duration,note.duration))
            if prior.end<=note.start or tail:lane=index;break
        if lane==len(lanes):lanes.append(note)
        else:lanes[lane]=note
        voices[note.id]=lane
    return voices


def slur_conflicts(p,item,lyric_links=None,voices=None):
    """Lyrics own any positively overlapping slur span in the same voice.

    Compare attack spans, not note tails. Consecutive arcs may share an endpoint
    and independent polyphonic voices may share time without a conflict.
    """
    notes=slur_notes(p,item)
    if len(notes)<2:return False
    a,b=notes[0].start,notes[-1].start
    if a==b:return False
    if lyric_links is None:
        from lingfeng.engraving.lyrics import melisma_links
        lyric_links=melisma_links(p)
    voices=melody_voices(p.notes) if voices is None else voices
    selected={voices[n.id] for n in notes}
    return any(a<right and left<b and selected.intersection(voices.get(ident) for ident in (left_id,right_id))
               for left,right,left_id,right_id in lyric_links)


def can_add_slur(p,note_ids):
    notes=slur_notes(p,dict(note_ids=note_ids))
    return len(notes)>=2 and notes[0].start<notes[-1].start and not slur_conflicts(p,dict(note_ids=[n.id for n in notes]))


def add_slur(p,note_ids):
    notes=slur_notes(p,dict(note_ids=note_ids))
    if len(notes)<2 or notes[0].start==notes[-1].start:
        raise ValueError('请选择至少两个不同起点的旋律音符。')
    ids=[n.id for n in notes]
    if slur_conflicts(p,dict(note_ids=ids)):
        raise ValueError('歌词连音优先：所选连音弧与歌词 /- 连音冲突。')
    items=[item for item in p.notation.get('symbols',[]) if not (item['kind']=='slur' and item.get('note_ids')==ids)]
    items.append(dict(kind='slur',start=notes[0].start,end=notes[-1].end,note_ids=ids))
    p.notation['symbols']=items


def shift_presentation(p,index,tick,duration,count=1):
    for row in p.notation.get('forced_rows',[]):
        row[0]+=count*(row[0]>=index);row[1]+=count*(row[1]>index)
    for row in p.notation.get('forced_row_fonts',[]):
        row[0]+=count*(row[0]>=index);row[1]+=count*(row[1]>index)
    for item in p.notation.get('compressions',[]):
        for key in ('start','first_end','hidden_start','hidden_end','end'):
            item[key]+=count*(item[key]>=index if key in ('start','hidden_start') else item[key]>index)
    for item in p.notation.get('symbols',[]):
        if item['start']>=tick:item['start']+=duration
        if item['end']>tick:item['end']+=duration


def validate_presentation(p):
    n=len(p.measures)
    rows=p.notation.get('forced_rows',[])
    if any(not isinstance(r,list) or len(r)!=2 or not all(type(v) is int for v in r) or not 0<=r[0]<r[1]<=n for r in rows):raise ValueError('局部分行设置无效。')
    if any(a[1]>b[0] for a,b in zip(sorted(rows),sorted(rows)[1:])):raise ValueError('局部分行设置重叠。')
    fonts=p.notation.get('forced_row_fonts',[])
    if any(not isinstance(r,list) or len(r)!=3 or not all(type(v) is int for v in r) or not 0<=r[0]<r[1]<=n or not 1<=r[2]<=16 for r in fonts):raise ValueError('局部分行设置无效。')
    for item in p.notation.get('symbols',[]):
        if item.get('kind') not in ANNOTATION_LABELS or not all(type(item.get(k)) is int for k in ('start','end')) or not 0<=item['start']<item['end']<=p.end:raise ValueError('谱面符号设置无效。')
        if item['kind']=='slur':
            ids=item.get('note_ids')
            if (not isinstance(ids,list) or len(ids)<2 or not all(isinstance(ident,str) and ident for ident in ids)
                    or len(ids)!=len(set(ids))):raise ValueError('连音弧音符设置无效。')
    for item in p.notation.get('compressions',[]):
        if item.get('kind') not in ('repeat','dc','ds','dc_nr','ds_nr','coda') or not all(type(item.get(k)) is int for k in ('start','first_end','hidden_start','hidden_end','end')):raise ValueError('反复排版设置无效。')
        a,b,c,d,z=(item[k] for k in ('start','first_end','hidden_start','hidden_end','end'))
        if not 0<=a<b<=c<d<=z<=n:raise ValueError('反复排版设置无效。')
