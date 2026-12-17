// SPDX-License-Identifier: GPL-3.0-only
// Diagnostic adapter for the pinned BRD reader. Raw units, zero-based layer IDs.
#include "lib/parser/parser.h"
#include <cstring>
#include "lib/structure/utils.h"
#include <cstdio>
#include <set>
#include <filesystem>
#include <algorithm>
int main(int argc, char** argv) {
 if(argc!=3 || !std::filesystem::is_directory(argv[2]))return 1;
 auto board=parse_file(argv[1]); if(!board)return 2;
 auto& f=*board;
 auto type=[&](uint32_t k){return f.ptrs.count(k)?*(uint8_t*)f.ptrs.at(k):0;};
 auto str=[&](uint32_t k){return f.strings.count(k)?f.strings.at(k):"";};
 auto net=[&](uint32_t p){return type(p)==4 && type(f.get_x04(p).ptr1)==0x1b ? f.get_x04(p).ptr1 : 0;};
 auto out=[&](const char* name){
  FILE* file=fopen((std::filesystem::path(argv[2])/name).c_str(),"wx");
  if(!file)throw std::runtime_error("choose a new output directory");
  return file;
 };
 auto outlines=out("regions.tsv"), cuts=out("cutouts.tsv");
 auto poses=out("poses.tsv");
 auto profiles=out("profiles.tsv"), special=out("special.tsv");
 auto charts=out("charts.tsv"), pads=out("pads.tsv");
 auto layers=out("layers.tsv"), nets=out("nets.tsv"), components=out("components.tsv"),
  pins=out("pins.tsv"), vias=out("vias.tsv"), traces=out("traces.tsv"), edges=out("edges.tsv");
 auto& stack=f.x2A_map.at(std::get<1>(f.layers[4])).reference_entries;
 int count=0;
 for(auto& e:stack)fprintf(layers,"%d\t%s\n",count++,str(e.ptr));
 if(count!=44)return 3;
 std::vector<uint32_t> objects;
 for(auto& p:f.ptrs){
  int t=type(p.first);
  if(t==0x31){auto a=f.get_x31(p.first);auto b=f.get_x30(a.str_graphic_wrapper_ptr);
   if(b.subtype==7)fprintf(charts,"%u\t%d\t%d\t%s\n",b.layer,b.coords[0],b.coords[1],a.s.c_str());}
  if(t==5||t==0x14||t==0x1b||t==0x2d||t==0x28||t==0x34||t==0x32||t==0x33)objects.push_back(p.first);
 }
 // Supplemental audit for custom copper and the per-layer pad definitions.
 std::set<uint32_t> templates, shapes;
 for(auto& p:f.ptrs)if(type(p.first)==0x1c)templates.insert(p.first);
 for(auto k:templates){
  auto g=f.get_x1C(k);
  if(g.layer_count<1 || g.parts.size()!=21u+4u*g.layer_count) return 9;
  for(unsigned i=0;i<g.layer_count;i++){
   auto& anti=g.parts.at(21+i*4);
   auto& land=g.parts.at(23+i*4);
   auto link=g.parts.at(24+i*4).str_ptr;
   if(land.t==22){
    if(type(link)!=0x28) return 10;
    shapes.insert(link);
   }
   fprintf(profiles,"%u\t%s\t%u\t%u\t%u\t%u\t%u\t%u\t%u\t%d\t%d\t%u\t%d\t%d\t%d\t%d\t%u\n",
       k,str(g.pad_str),g.layer_count,i,int(g.pad_info.pad_type),g.un8[4],g.un9[0],g.un9[1],
       anti.t,anti.w,anti.h,land.t,land.w,land.h,land.x3,int32_t(land.z),link);
  }
 }
 std::sort(objects.begin(),objects.end());
 for(auto k:objects){
  int t=type(k);
  if(t==0x1b)fprintf(nets,"%u\t%s\n",k,str(f.get_x1B(k).net_name));
  if(t==0x2d){
   auto a=f.get_x2D(k);
   auto fp=type(a.un4)==0x2b?str(f.get_x2B(a.un4).footprint_string_ref):"";
   fprintf(components,"%u\t%s\t%d\t%d\t%u\t%u\t%s\t%u\t%u\n",k,
       x2D_refdes(k,&f).value_or("").c_str(),a.coords[0],a.coords[1],a.rotation,a.layer,fp,a.bitmask1,a.un0);
  }
  if(t==0x32) {
   auto a=f.get_x32(k);
   if(type(a.ptr3)!=0x2d)continue;
   if(type(a.ptr5)==0x0d) {
    auto paddef=f.get_x0D(a.ptr5);
    if(type(paddef.pad_ptr)!=0x1c)return 8;
    // Two adjacent 32-bit fields are tested against every placed terminal below.
    auto profile=f.get_x1C(paddef.pad_ptr);
    auto part=profile.parts.at(23);
    fprintf(poses,"%u\t%d\t%d\t%u\t%u\t%d\t%d\n",k,paddef.coords[1],int32_t(paddef.un3),paddef.rotation,paddef.bitmask,part.x3,int32_t(part.z));
    auto key=paddef.pad_ptr;
    if(type(key)==0x1c){
     auto &p=profile;
     fprintf(pads,"%u\t%s\t%u\t%u",k,str(p.pad_str),p.layer_count,p.un8[4]);
     for(int offset: {0,14,16,23}){
      if(p.parts.size()>size_t(offset)) {
       auto &g=p.parts[offset];
       fprintf(pads,"\t%u\t%d\t%d",g.t,g.w,g.h);
      } else fprintf(pads,"\t0\t0\t0");
     }
     fprintf(pads,"\n");
    }
   }
   fprintf(pins,"%u\t%u\t%u\t%s\t%d\t%d\t%d\t%d\t%u\n",k,a.ptr3,net(a.ptr1),
       x32_pin_name(k,&f).value_or("").c_str(),a.coords[0],a.coords[1],a.coords[2],a.coords[3],a.layer);
  }
  if(t==0x33){
   auto a=f.get_x33(k);
   uint32_t pk=a.ptr4,code=0;
   if(type(pk)==0x2f){
     x2F<A_174> link{}; std::memcpy(&link,f.ptrs.at(pk),32);
     if(link.un[1]!=k)return 6;
     pk=link.un[0]; code=link.un[4];
   }
   if(type(pk)!=0x1c)return 7;
   auto padstack=f.get_x1C(pk);
   auto pad=str(padstack.pad_str);
   fprintf(vias,"%u\t%u\t%d\t%d\t%u\t%u\t%s\t%u\t%u\t%u\n",k,net(a.ptr1),
       a.coords[0],a.coords[1],a.subtype,a.layer,pad,padstack.layer_count,code,padstack.un8[4]);
  }
  if(t!=5&&t!=0x14&&t!=0x28&&t!=0x34)continue;
  FILE* geometry = t==5?traces:t==0x14?edges:t==0x28?outlines:cuts;
  uint32_t n=0,network=0; unsigned sub=0,layer=0;
  if(t==5) {
   auto a=f.get_x05(k); n=a.first_segment_ptr; sub=a.subtype; layer=a.layer; network=net(a.ptr1);
  }else if(t==0x28) {
   auto a=f.get_x28(k);
   if(shapes.erase(k))geometry=special;
   else if(a.subtype!=6 || type(a.ptr1)!=4)continue;
   n=a.first_segment_ptr; sub=a.subtype; layer=a.layer; network=net(a.ptr1);
  }else if(t==0x34) {
   auto a=f.get_x34(k);
   if(type(a.ptr1)!=0x28)continue;
   auto parent=f.get_x28(a.ptr1);
   if(parent.subtype!=6 || type(parent.ptr1)!=4)continue;
   n=a.ptr2; sub=a.ptr1; layer=parent.layer; network=net(parent.ptr1);
  }else{
   auto a=f.get_x14(k); if(type(a.ptr1)==0x2b||type(a.ptr1)==0x2d) continue;
   n=a.ptr2; sub=a.subtype; layer=a.layer;
  }
  std::set<uint32_t> seen;
  auto emit=[&](const auto& s,int dir=0,double x=0,double y=0,double r=0){
   fprintf(geometry,"%u\t%u\t%u\t%u\t%u\t%u\t%d\t%d\t%d\t%d\t%d\t%.17g\t%.17g\t%.17g\n",
      k,network,sub,layer,n,s.width,s.coords[0],s.coords[1],s.coords[2],s.coords[3],dir,x,y,r);
   n=s.next;
  };
  while(true){
   if(!seen.insert(n).second)return 4;
   if(type(n)==1){auto a=f.get_x01(n);auto c=x01_center(&a);
       emit(a,a.subtype==0?-1:1,c.first,c.second,cfp_to_double(a.r));}
   else if(type(n)==0x15)emit(f.get_x15(n));
   else if(type(n)==0x16)emit(f.get_x16(n));
   else if(type(n)==0x17)emit(f.get_x17(n));
   else break;
  }
 }
 if(!shapes.empty())return 11;
 for(auto file:{profiles,special,poses,outlines,cuts,pads,charts,layers,nets,components,pins,vias,traces,edges})if(fclose(file)!=0)return 5;
 return 0;
}
