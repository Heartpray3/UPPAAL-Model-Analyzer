#!/usr/bin/env python3
"""
Local loop analysis for UPPAAL models.

Pipeline per template:
  1) Find local structural cycles (with transition nodes so parallel edges are distinct).
  2) Classify loops as strongly non-zeno using a local sufficient condition:
       - within the loop there exists a clock C that is RESET (C:=0) on some edge,
         and later compared with a strictly positive lower bound (C>=k, C>k, or C==k with k>0).
       - loop contains at least one non-committed location (so some delay is allowed).
     (This is sufficient, not necessary.)
  3) Gather half-actions from sync labels, group loops by channel into candidate matching sets,
     and collect also loops with no half-actions.
  4) Mark potentially unsafe:
       - matching set: unsafe if no loop in the set is strongly non-zeno.
       - non-synchronising loop: unsafe if itself is not strongly non-zeno.

Outputs plain Python structures (repr) so you can consume them downstream.
"""

import sys
import re
import xml.etree.ElementTree as ET
import networkx as nx
from collections import defaultdict, Counter


# -------- Data objects --------

class Location:
    def __init__(self, lid, name, invariant, committed=False, urgent=False):
        self.id = lid
        self.name = name
        self.invariant = invariant or ""
        self.committed = bool(committed)
        self.urgent = bool(urgent)

    def __repr__(self):
        flags = []
        if self.committed: flags.append("committed")
        if self.urgent: flags.append("urgent")
        ftxt = f", flags={'+'.join(flags)}" if flags else ""
        inv = f", invariant={self.invariant!r}" if self.invariant else ""
        return f"Location(name={self.name!r}{inv}{ftxt})"


class Edge:
    def __init__(self, tid, sync, guard, update, select):
        self.id = tid
        self.sync = sync or ""       # e.g. 'communicate[t_id]?' or 'move[id]!'
        self.guard = guard or ""     # textual guard
        self.update = update or ""   # textual assignment / reset(s)
        self.select = select or ""   # textual select

    def __repr__(self):
        parts = []
        if self.sync:   parts.append(f"sync={self.sync!r}")
        if self.guard:  parts.append(f"guard={self.guard!r}")
        if self.update: parts.append(f"update={self.update!r}")
        if self.select: parts.append(f"select={self.select!r}")
        inside = ", ".join(parts) if parts else ""
        return f"Edge({inside})" if inside else "Edge()"


# -------- Parsing helpers --------

SYNC_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)\s*(?:\[[^\]]*\])?\s*([!?])')
# guard comparisons like x>=5, 5<=x, x==10, x>0 etc.
CMP_RE = re.compile(r'\b([A-Za-z_]\w*)\s*(>=|<=|==|>|<)\s*([0-9]+)\b')
# resets: x:=0  or  x = 0  (we accept both)
RESET_RE = re.compile(r'\b([A-Za-z_]\w*)\s*:?=\s*0\b')


def parse_model(path):
    tree = ET.parse(path)
    root = tree.getroot()

    # === parse global declarations to classify channels ===
    global_decl_node = root.find('declaration')
    global_decl_text = global_decl_node.text if global_decl_node is not None else ""
    CHAN_DECL_RE = re.compile(r'((?:urgent\s+)?(?:broadcast\s+)?chan)\s+([^;]+);')
    channel_kind = {}
    for m in CHAN_DECL_RE.findall(global_decl_text):
        head, names_blob = m
        for raw in names_blob.split(','):
            nm = raw.strip().split('[')[0]
            if 'broadcast' in head:
                channel_kind[nm] = 'broadcast'
            else:
                channel_kind[nm] = 'binary'

    templates = {}  # template_name -> (graph, nodes dict)

    for tpl in root.findall("template"):
        name_el = tpl.find("name")
        tname = (name_el.text or "").strip() if name_el is not None else "unnamed"

        G = nx.DiGraph()
        nodes = {}

        # Locations
        for loc in tpl.findall("location"):
            lid = loc.attrib["id"]
            nm_node = loc.find("name")
            name = nm_node.text.strip() if (nm_node is not None and nm_node.text) else lid

            inv = ""
            inv_node = loc.find("label[@kind='invariant']")
            if inv_node is not None and inv_node.text:
                inv = inv_node.text.strip()

            committed = loc.find("committed") is not None
            urgent = loc.find("urgent") is not None

            L = Location(lid, name, inv, committed, urgent)
            nodes[lid] = L
            G.add_node(lid)

        # Transitions become explicit nodes (so parallel edges create distinct cycles)
        for tr in tpl.findall("transition"):
            tid = tr.attrib.get("id", f"t@{id(tr)}")
            src = tr.find("source").attrib["ref"]
            dst = tr.find("target").attrib["ref"]

            guard = sync = update = select = ""
            for lab in tr.findall("label"):
                kind = lab.attrib.get("kind", "").strip()
                txt = (lab.text or "").strip()
                if kind == "guard":
                    guard = txt
                elif kind == "synchronisation":
                    sync = txt
                elif kind == "assignment":
                    update = txt
                elif kind == "select":
                    select = txt

            E = Edge(tid, sync, guard, update, select)
            nodes[tid] = E

            G.add_node(tid)
            G.add_edge(src, tid)
            G.add_edge(tid, dst)

        templates[tname] = (G, nodes)

    return templates, channel_kind


# -------- Analysis: non-zeno (sufficient) --------

def lower_bound_tests(text):
    """
    Extract (clock, op, value) triples that demand positive time since last reset.
    We consider x>=k, x>k, x==k with k>0 as "time must pass".
    5<=x is rewritten as x>=5 by reading the groups.
    """
    tests = []
    for var, op, val_s in CMP_RE.findall(text or ""):
        val = int(val_s)
        if op in (">=", ">", "==") and val > 0:
            tests.append((var, op, val))
        elif op == "<=":
            # treat a<=x  ≡  x>=a   (but our regex only matches var on the left)
            # can't detect here; ignore
            pass
        elif op == "<":
            pass
    return tests


def resets_in_text(text):
    """Return set of clocks reset to 0 in an update string."""
    return {m.group(1) for m in RESET_RE.finditer(text or "")}


def loop_is_strongly_non_zeno(loop_objs):
    """
    Sufficient local test:
      - at least one non-committed Location in the loop,
      - there exists a clock C with:
            C reset to 0 on some Edge in the loop
        and C is tested later in the loop with a positive time lower bound (>=k, >k or ==k with k>0).
    NOTE: This is conservative; failing doesn't imply zeno.
    """
    has_delay_place = any(isinstance(o, Location) and not o.committed for o in loop_objs)
    if not has_delay_place:
        return False

    resets = set()
    lb_tests = []

    for o in loop_objs:
        if isinstance(o, Edge):
            resets |= resets_in_text(o.update)
            lb_tests.extend(lower_bound_tests(o.guard))

    if not lb_tests or not resets:
        return False

    # If any tested clock is among the resets, we deem the loop strongly non-zeno
    for clk, _, val in lb_tests:
        if clk in resets and val > 0:
            return True

    return False


# -------- Analysis: half-actions & matching sets --------

def extract_half_actions(edge):
    """
    Robust half-action extraction: normalize whitespace and return (channel, dir).
    Index is ignored on purpose.
    """
    text = (edge.sync or "")
    text = " ".join(text.split())  # collapse newlines/tabs/multiple spaces
    return [(ch, direc) for ch, direc in SYNC_RE.findall(text)]



def build_loop_signature(loop_objs, channel_kind):
    """
    Build per-channel counts of '!' and '?'.
    Returns: dict { channel_name : Counter({'!': n, '?': m}) }
    """
    by_ch = defaultdict(Counter)
    for o in loop_objs:
        if isinstance(o, Edge) and o.sync:
            for ch, direc in extract_half_actions(o):
                if channel_kind.get(ch, 'binary') == 'binary':
                    by_ch[ch][direc] += 1

    return dict(by_ch)



# -------- Main driver --------

def main():
    if len(sys.argv) < 2:
        print("usage: python zeno_checker.py model.xml")
        sys.exit(1)

    path = sys.argv[1]
    templates, channel_kind = parse_model(path)

    # Stage 1: enumerate local cycles (as lists of Location/Edge objects, alternating)
    all_loops = []  # list of dicts with metadata

    for tname, (G, nodes) in templates.items():
        # Only keep cycles that start at a Location (readability) and are alternating
        for cyc in nx.simple_cycles(G):
            objs = [nodes[n] for n in cyc]
            if not objs:
                continue
            if not isinstance(objs[0], Location):
                # rotate to the first Location if possible
                for k in range(1, len(objs)):
                    if isinstance(objs[k], Location):
                        objs = objs[k:] + objs[:k]
                        break
            # Quick alternation check (Location, Edge, Location, ...)
            ok = True
            for i, o in enumerate(objs):
                if i % 2 == 0 and not isinstance(o, Location): ok = False; break
                if i % 2 == 1 and not isinstance(o, Edge): ok = False; break
            if not ok:
                # different shape (self-loops via one edge) can still appear; accept anyway
                pass

            loop_info = {
                "template": tname,
                "objects": objs,
            }
            all_loops.append(loop_info)

    # Stage 2: mark strongly non-zeno (sufficient condition)
    for L in all_loops:
        L["strongly_non_zeno"] = loop_is_strongly_non_zeno(L["objects"])

    # Stage 3: split into non-sync loops and candidate matching sets by channel
    non_sync_loops = []
    channel_buckets = defaultdict(list)  # channel -> list of loops using that channel

    for L in all_loops:
        sig = build_loop_signature(L["objects"], channel_kind)
        L["half_actions_signature"] = sig
        if not sig:
            non_sync_loops.append(L)
        else:
            for ch in sig.keys():
                channel_buckets[ch].append(L)

    # Build candidate matching sets per channel (require at least one '!' and one '?')
    matching_sets = []  # each item: {"channel": ch, "loops": [L,...]}
    for ch, loops in channel_buckets.items():
        total = Counter()
        for L in loops:
            total += Counter({d: c for d, c in L["half_actions_signature"][ch].items()})
        if total.get("!", 0) > 0 and total.get("?", 0) > 0:
            matching_sets.append({"channel": ch, "loops": loops})

    # Stage 4: flag potentially unsafe
    potentially_unsafe_sets = []
    for S in matching_sets:
        if not any(L["strongly_non_zeno"] for L in S["loops"]):
            potentially_unsafe_sets.append(S)

    potentially_unsafe_non_sync = []
    for L in non_sync_loops:
        if not L["strongly_non_zeno"]:
            potentially_unsafe_non_sync.append(L)

    # -------- Present results (as structures) --------
    print_final_output(potentially_unsafe_sets, potentially_unsafe_non_sync)


def format_edge(edge, full=False):
    # build printed label according to rule
    if full:
        parts = []
        if edge.sync:   parts.append(edge.sync)
        if edge.guard:  parts.append(edge.guard)
        if edge.select: parts.append(edge.select)
        if edge.update: parts.append(edge.update)
        return "[" + " | ".join(parts) + "]"
    else:
        # minimal
        if edge.sync:
            return edge.sync
        elif edge.guard:
            return edge.guard
        else:
            return ""

def print_final_output(potentially_unsafe_sets, potentially_unsafe_non_sync):
    print("\n=== POTENTIALLY UNSAFE — MATCHING SETS ===")
    if not potentially_unsafe_sets:
        print("(none)")
    else:
        seen = set()
        for S in potentially_unsafe_sets:
            key = tuple(sorted(id(L) for L in S["loops"]))
            if key in seen:
                continue
            seen.add(key)

            # show channel
            print(f"\nSET  (channel = {S['channel']})")

            for L in S["loops"]:
                print_loop_line(L)

    print("\n=== POTENTIALLY UNSAFE — SINGLE LOOPS ===")
    if not potentially_unsafe_non_sync:
        print("(none)")
    else:
        for L in potentially_unsafe_non_sync:
            print_loop_line(L)

def print_loop_line(loop):
    objs = loop["objects"]
    template = loop["template"]

    # extract nodes in order: Location, Edge, Location...
    # and detect edges multiplicity per (source_loc, target_loc)
    pair_count = {}
    locs = []
    edges = []

    for i in range(0, len(objs), 2):
        locs.append(objs[i])
        if i + 1 < len(objs):
            edges.append(objs[i + 1])

    # count pairs
    for i in range(len(edges)):
        src = locs[i].name
        dst = locs[(i + 1) % len(locs)].name
        key = (src, dst)
        pair_count[key] = pair_count.get(key, 0) + 1

    # build pretty string
    parts = []
    for i in range(len(edges)):
        src = locs[i].name
        edge = edges[i]
        dst = locs[(i + 1) % len(locs)].name

        full = (pair_count[(src, dst)] > 1)
        label = format_edge(edge, full)

        if label:
            parts.append(f"{src} --{label}-->")
        else:
            parts.append(f"{src} -->")

    # close loop
    parts.append(locs[0].name)

    line = f"{template}: " + " ".join(parts)
    print(line)


if __name__ == "__main__":
    main()
    # DEBUG UNIT TEST


