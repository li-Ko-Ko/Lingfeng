"""Show the assigned source in property editors and tooltips."""
from lingfeng.music.drums import BUILTINS, has_drawn_performance
from lingfeng.platform.i18n import tr, tr_en


def preset_name(key,name):
    return tr_en(name) if key in BUILTINS else name


def source_name(project,block,translate=tr):
    if block.hits is not None:
        if has_drawn_performance(block):return translate('单次鼓点')
        return translate('自定义鼓型' if block.hits or block.pattern else '空白节奏块')
    if block.pattern in BUILTINS:return preset_name(block.pattern,BUILTINS[block.pattern])
    return next(p.name for p in project.drum_patterns if p.id==block.pattern)
