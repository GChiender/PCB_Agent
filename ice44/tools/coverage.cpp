// Midpoint integration along one axis, exact polygon interval union along the other.
// Counter-clockwise shells, clockwise holes. No EDA plugin and no CAM output.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <vector>

namespace {
struct Edge {
    double x, y, slope;
    int stop, channel, direction;
};
struct Crossing {
    double x;
    int channel, direction;
};
using Counts = std::array<int,4>;

// Channels are the board profile, live copper, drill voids, omitted R11 pads.
void split(double from, double to, double step, int row, int nx, int ny,
           bool swap, const Counts& count, double* out) {
    const int across = swap ? ny : nx;
    const bool frame = count[0] > 0;
    const bool copper = count[1] > 0;
    const bool hole = count[2] > 0;
    const bool extra = count[3] > 0;
    if (!frame && !copper) return;
    while (from < to) {
        const int cell = std::clamp(static_cast<int>(std::floor(from / 10.0)),0,across-1);
        const double end = cell == across-1 ? to : std::min(to,10.0*(cell+1));
        double* slot = out + 7*(swap ? cell*nx+row : row*nx+cell);
        const double area=(end-from)*step;
        if (frame) {
            slot[0] += area;
            if (hole) slot[1] += area;
            if (copper) {
                slot[2] += area;
                if (!hole) slot[3] += area;
                if (count[1]>1) slot[5] += area;
            } else if (!hole && extra) {
                slot[4] += area;
            }
        } else if (copper) {
            slot[6] += area;
        }
        from=end;
    }
}
}

extern "C" int measure(int nx,int ny,int per_cell,int swap,int rings,
                      const int32_t* channels,const int32_t* sizes,
                      int points,const double* xy,double* out) noexcept {
    if (nx<=0||ny<=0||nx>256||ny>256||per_cell<1||per_cell>20000||
        rings<=0||points<=0||(swap!=0 && swap!=1)) return 1;
    try {
        const int n=(swap?nx:ny)*per_cell;
        const double step=10.0/per_cell;
        std::vector<std::vector<Edge>> buckets(n);
        const auto index=[&](double coord) {
            return std::clamp(static_cast<int>(std::ceil(coord/step-.5)),0,n);
        };
        int offset=0;
        for (int r=0;r<rings;++r) {
            int channel=channels[r], m=sizes[r];
            if (channel<0||channel>3||m<4||m>points-offset) return 2;
            const double* p=xy+2LL*offset;
            for(int i=1;i<m;++i,p+=2){
                double x1=p[swap],y1=p[1-swap],x2=p[2+swap],y2=p[3-swap];
                if(y1==y2) continue;
                int first=index(std::min(y1,y2)),last=index(std::max(y1,y2));
                if(first==last) continue;
                int sign=(y2<y1 ? 1 : -1)*(swap ? -1 : 1);
                buckets[first].push_back({x1,y1,(x2-x1)/(y2-y1),last,channel,sign});
            }
            offset+=m;
        }
        if(offset!=points) return 3;
        std::vector<Edge> active;
        std::vector<Crossing> events;
        for(int j=0;j<n;++j){
            const double y=(j+.5)*step;
            active.erase(std::remove_if(active.begin(),active.end(),
              [&](const auto& e){return j>=e.stop;}),active.end());
            active.insert(active.end(),buckets[j].begin(),buckets[j].end());
            events.clear();
            for(const Edge& e:active) {
                const double x=e.x+(y-e.y)*e.slope;
                if (!std::isfinite(x)) return 4;
                events.push_back({x,e.channel,e.direction});
            }
            std::sort(events.begin(),events.end(),[](const auto& a,const auto& b){return a.x<b.x;});
            Counts count{};
            double prev=0;
            for(const auto& e:events){
                if (prev<e.x) split(prev,e.x,step,j/per_cell,nx,ny,swap,count,out);
                count[e.channel]+=e.direction;
                prev=e.x;
            }
            if(count!=Counts{}) return 5;
        }
        return 0;
    } catch (...) {return 6;}
}
