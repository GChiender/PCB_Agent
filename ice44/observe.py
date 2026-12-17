"""Optional logging only for a scratch build of the pinned pcb-rnd 3.0.3 source."""

import argparse
from pathlib import Path
import re


def require(test, why):
    if not test:
        raise ValueError(why)


def insert(text, mode):
    require("S44_" not in text, "already instrumented")
    if mode == "progress":
        marker = "\t\tdrawn += pcb_net_map_subnets(&sctx, acc, &subnets);"
        replacement = (
            '        fprintf(stderr, "S44_BEGIN %s\\n", net->name); fflush(stderr);\n'
            + marker
            + '\n        fprintf(stderr, "S44_END %s\\n",net->name); fflush(stderr);'
        )
    elif mode == "masks":
        hook = "static void stat_do_export(rnd_hid_t *hid, rnd_hid_attr_val_t *options)"
        require(text.count(hook) == 1, "unexpected stat interface")
        text = text.replace(
            hook,
            r"""
static void s44_runtime_faces(pcb_data_t *data, const char *field)
{
    PCB_PADSTACK_LOOP(data) {
        int n;
        unsigned long long holes = 0, pads = 0, groups = 0;
        const char *key = pcb_attribute_get(&padstack->Attributes, field);
        pcb_pstk_proto_t *pr = pcb_pstk_get_proto(padstack);
        if (key == NULL || pr == NULL) {
            puts("S44_ERROR missing attributes");
            continue;
        }
        for(n = 0; n < 44; n++) {
            rnd_layergrp_id_t gid = PCB->LayerGroups.cache.copper[n];
            pcb_layergrp_t *grp = pcb_get_layergrp(PCB, gid);
            if (grp == NULL || grp->len != 1) {
                puts("S44_ERROR ambiguous layer group");
                return;
            }
            if (pcb_pstk_bb_drills(PCB, padstack, gid, NULL)) holes |= 1ULL << n;
            if (pcb_pstk_shape_at(PCB, padstack, &PCB->Data->Layer[grp->lid[0]]) != NULL) pads |= 1ULL << n;
            if (pcb_pstk_shape_gid(PCB, padstack, gid, 0, NULL) != NULL) groups |= 1ULL << n;
        }
        printf("S44_RUNTIME %s %ld %011llx %011llx %011llx %d %d\n",
            key, (long)padstack->ID, holes, pads, groups, (int)pr->hplated, pr->mech_idx >= 0);
    }
    PCB_END_LOOP;
}

"""
            + hook,
        )
        marker = "\tPCB_SUBC_LOOP(PCB->Data) {"
        replacement = (
            r"""
    if (!PCB->LayerGroups.cache.copper_valid)
        pcb_layergrp_copper_cache_update(&PCB->LayerGroups);
    if (PCB->LayerGroups.cache.copper_len == 44) {
        int n;
        for(n = 0; n < 44; n++) {
            rnd_layergrp_id_t gid = PCB->LayerGroups.cache.copper[n];
            pcb_layergrp_t *grp = pcb_get_layergrp(PCB, gid);
            if (grp == NULL || grp->len != 1) {
                puts("S44_ERROR missing group");
                return;
            }
            printf("S44_LAYER %d %ld %s\n", n+1, (long)grp->lid[0], PCB->Data->Layer[grp->lid[0]].name);
        }
        s44_runtime_faces(PCB->Data, "s44_id");
        PCB_SUBC_LOOP(PCB->Data) {
            s44_runtime_faces(subc->data, "s44_pin");
        }
        PCB_END_LOOP;
    }
    else puts("S44_ERROR layer count");
"""
            + marker
        )
    elif mode == "objects":
        marker = '\t\t\tprintf("%ld: %s: %s\\n", v->uid, v->type, v->title);'
        replacement = (
            r"""            {
                int group, at;
                pcb_idpath_t *path;
                printf("S44_OBJECTS %ld", v->uid);
                for(group = 0; group < 2; ++group) {
                    for(path = pcb_idpath_list_first(&v->objs[group]); path; path = pcb_idpath_list_next(path)) {
                        printf(" %d:", group);
                        for(at = 0; at < path->len; ++at)
                            printf("%s%ld", at ? "/" : "", path->id[at]);
                    }
                }
                printf("\n");
            }
"""
            + marker
        )
    else:
        raise ValueError("select progress, objects or masks")
    require(text.count(marker) == 1, "unknown pcb-rnd source")
    return text.replace(marker, replacement)


def groups(text):
    heads = re.findall(r"(?m)^(\d+): ([^:\n]+): .+$", text)
    markers = re.findall(r"(?m)^S44_OBJECTS (\d+)(.*)$", text)
    require(len(markers) == len(heads) > 0, "missing editor object IDs")
    result = []
    for (uid, kind), (row, parts) in zip(heads, markers):
        require(uid == row and parts.strip(), "inconsistent report identifier")
        sides = [[], []]
        for entry in parts.split():
            require(re.fullmatch(r"[01]:[1-9]\d*(?:/[1-9]\d*)*", entry), "invalid object path")
            bucket, path = entry.split(":")
            sides[int(bucket)].append(int(path.split("/")[-1]))
        result.append((int(uid), kind, tuple(map(tuple, sides))))
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["objects", "progress", "masks"])
    mode = p.parse_args().mode
    src = Path("src", "drc.c" if mode == "objects" else "netlist.c")
    if mode == "masks":
        src = Path("src_plugins/export_stat/stat.c")
    src.write_text(insert(src.read_text(), mode))
