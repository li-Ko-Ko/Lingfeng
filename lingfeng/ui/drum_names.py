"""Show the assigned source in property editors and tooltips."""
from lingfeng.music.drums import SAVED_PATTERN_NAMES, has_drawn_performance
from lingfeng.platform.i18n import tr, tr_en


def preset_name(key,name):
    return tr_en(name) if key in SAVED_PATTERN_NAMES else name


def source_name(project,block,translate=tr):
    if block.hits is not None:
        if has_drawn_performance(block):return translate('单次鼓点')
        return translate('自定义鼓型' if block.hits or block.pattern else '空白节奏块')
    if block.pattern in SAVED_PATTERN_NAMES:return preset_name(block.pattern,SAVED_PATTERN_NAMES[block.pattern])
    return next(p.name for p in project.drum_patterns if p.id==block.pattern)
