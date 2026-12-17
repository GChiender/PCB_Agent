// Weighted A* for a few low-speed controls on the two surface layers.
// Geometry + penalties are supplied by route.py. The result is rechecked in KiCad.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <queue>
#include <utility>
#include <vector>
using namespace std;
struct Node {
    int f, dist, n;
    bool operator<(const Node &o) const {
        if(f!=o.f) return f>o.f;
        if(dist!=o.dist) return dist<o.dist;
        return n>o.n;
    }
};
extern "C" int route(int w,int h, const uint8_t* block,const uint8_t* vb,
          const uint8_t* cost,int start,int target,int* result,int limit,int fee,int dir) {
    const int N=w*h;
    if(block[start]) return -1;
    if(block[target]) return -2;
    int goalx=target%w,goaly=target/w;
    auto estimate=[&](int pos) {
        int x=abs(pos%w-goalx), y=abs(pos%N/w-goaly);
        return (max(x,y)*105+min(x,y)*43)/10+(pos>=N?fee:0);
    };
    vector<int> dist(2*N,numeric_limits<int>::max()), parent(2*N,-1);
    vector<int8_t> direction(2*N,-1);
    priority_queue<Node> heap;
    dist[start]=0; direction[start]=dir;
    heap.push(Node{estimate(start),0,start});
    int step[]={1,w+1,w,w-1,-1,-w-1,-w,-w+1};
    while(!heap.empty()){
        auto node=heap.top(); heap.pop();
        int p=node.n;
        if(node.dist!=dist[p]) continue;
        if(p==target) {
            int idx=0;
            while(p!=-1) {
                if(idx>=limit) return -3;
                result[idx++]=p;
                p=parent[p];
            }
            return idx;
        }
        auto push=[&](int q,int delta,int d) {
            int ds=dist[p]+delta;
            if(ds>=dist[q]) return;
            dist[q]=ds; parent[q]=p; direction[q]=d;
            heap.push(Node{ds+estimate(q),ds,q});
        };
        int d=direction[p];
        for(int i=0;i<8;i++){
            int q=p+step[i];
            if(q<0||q>=2*N||block[q]) continue;
            int dd=d==-1?0:min(abs(d-i),8-abs(d-i));
            if(dd>1) continue;
            push(q,(i%2?14:10)+(dd?65:0)+cost[q],i);
        }
        int q=p<N?p+N:p-N;
        if(!vb[p%N]&&!block[q]) push(q,fee,-1);
    }
    return 0;
}
