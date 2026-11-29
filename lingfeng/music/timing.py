"""Shared, meter-aware grid for drawing, snapping and time selection."""
from bisect import bisect_right


def grid_points(project, step, bars=0):
    if bars:return list(project.starts[::bars])+([project.end] if project.end not in project.starts[::bars] else [])
    return [tick for a,b in zip(project.starts,project.starts[1:]) for tick in range(a,b,max(1,step))]+[project.end]


def grid_bucket(project, tick, step, bars=0):
    return grid_cell(project.starts,tick,step,bars)


def grid_cell(starts,tick,step,bars=0):
    tick=max(0,min(starts[-1]-1,tick))
    row=bisect_right(starts,tick)-1
    if bars:
        first=row//bars*bars
        return [starts[first],starts[min(first+bars,len(starts)-1)]]
    step=max(1,step)
    left=starts[row]+(tick-starts[row])//step*step
    return [left,min(left+step,starts[row+1])]


def snap_time(project,tick,step,bars=0):
    a,b=grid_bucket(project,tick,step,bars)
    return a if tick-a<b-tick else b


def selected_measures(project,ranges):
    return [i for i,(a,b) in enumerate(zip(project.starts,project.starts[1:])) if any(x<b and y>a for x,y in ranges)]
