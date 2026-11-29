"""Editing the ending fill of the selected rhythm blocks."""
from lingfeng.music.drum_fills import FILL_GROUPS, FILL_NAMES
from lingfeng.music.drums import with_block_fill


def group_label(group):
    return {'One-beat fills':'一拍加花', 'Two-beat fills':'两拍加花', 'One-bar fills':'整小节加花'}.get(group,group)


def add_fill_menu(menu,owner,blocks,translate,source):
    if not blocks:return
    choices=menu.addMenu(translate('块尾加花（Fill）'))
    menu.fill_choices=choices
    current={b.fill for b in blocks}

    def apply(key):
        updates=[with_block_fill(b,key,reapply=key is not None) for b in blocks]
        if updates==blocks:return
        def change(project):
            for b in updates:project.put_drum_block(b)
        owner.mutate(translate('修改节奏块加花'),change,source=source)

    disable = choices.addAction(translate('取消加花'),lambda:apply(None))
    disable.setEnabled(any(current))
    choices.addSeparator()
    choices.groups = []
    for group, keys in FILL_GROUPS.items():
        family = choices.addMenu(translate(group_label(group)))
        choices.groups.append(family)
        for key in keys:
            option = family.addAction(FILL_NAMES[key],lambda checked=False,k=key:apply(k))
            option.setData(key)
            option.setCheckable(True)
            option.setChecked(current=={key})
        family.action_refs = family.actions()
    choices.action_refs = choices.actions()
