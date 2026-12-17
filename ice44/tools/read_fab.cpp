// SPDX-License-Identifier: GPL-3.0-only
// Only used with the pinned reader and verified design. Keep the raw output private.
#include "lib/parser/parser.h"
#include "lib/structure/utils.h"
#include <cstdio>
#include <map>
#include <string>
#include <tuple>

int main(int argc, char** argv) {
    if (argc != 2) return 1;
    auto board = parse_file(argv[1]);
    if (!board) return 2;
    auto& f = *board;
    std::map<uint32_t, std::tuple<int, int, std::string>> text;
    for (const auto& [key, obj] : f.ptrs) {
        if (*static_cast<uint8_t*>(obj) != 0x31) continue;
        auto label = f.get_x31(key);
        if (!f.ptrs.count(label.str_graphic_wrapper_ptr)) return 3;
        auto item = f.get_x30(label.str_graphic_wrapper_ptr);
        if (item.subtype != 1 || item.layer != 10) continue;
        if (label.s.find_first_of("\t\r\n") != std::string::npos) return 4;
        if (!text.emplace(key, std::make_tuple(item.coords[0],item.coords[1],label.s)).second) return 5;
    }
    printf("readable_material_rows\t%zu\n",ordered_stackup_materials(f).size());
    for (const auto& [key, row] : text) {
        auto& [x,y,s] = row;
        printf("%u\t%d\t%d\t%s\n",key,x,y,s.c_str());
    }
    return std::fflush(stdout) ? 6 : 0;
}
