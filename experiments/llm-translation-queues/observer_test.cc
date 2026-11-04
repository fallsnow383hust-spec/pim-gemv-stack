#include "observer.h"
struct Request { unsigned long long tag,instruction,va; bool pim=true; };
struct Waiter { Request request; unsigned long long submitted; bool merged=false; };
struct Op { std::vector<Waiter> waiters; };
struct Access {
 unsigned long long va,pa,submitted,completed,submission_order=0;
 bool returned=true,fault=false;unsigned page_shift=12;std::string path="walk";
};
struct Record {
 unsigned long long id,pc=123,address_ready,translations_done;
 std::vector<Access> addresses;
};
int main(){
 setenv("PREF_ROI","0",1);auto& s=pim::qd::state();
 Request a{1,1,4096},b{2,2,4096};Op leader{{{a,0,false}}},join{{{b,4,true}}};
 s.accept(a,0,0,0);s.transition(leader,0,0,0,0);s.transition(leader,1,1,0,0);
 s.transition(leader,2,3,2,0);s.transition(leader,5,3,2,0);
 s.accept(b,4,2,0);s.transition(join,0,4,2,0);s.transition(join,1,5,2,0);
 s.transition(join,2,6,2,0);leader.waiters.push_back(join.waiters.front());
 s.transition(leader,6,11,2,0);s.transition(leader,7,13,2,2);
 s.transition(leader,8,13,2,2);s.transition(leader,9,14,2,2);
 s.transition(leader,10,16,2,2);s.transition(leader,11,17,2,2);
 s.transition(leader,12,50,2,2);s.transition(leader,13,51,2,2);s.finish(leader,51);
 auto& t=s.completed.at(2).at(1);
 pim::qd::check(t.stages[6]==5 && t.stages[12]==33 && t.stages[2]==1 && t.capacity[1]==2);
 s.retire(Record{1,123,0,52,{{4096,8192,0,52}}});
 s.retire(Record{2,123,3,52,{{4096,8192,4,52}}});
 pim::qd::check(s.selected[0].count==2 && s.selected[0].merged==1);
 pim::qd::check(std::accumulate(s.selected[0].sums.begin(),s.selected[0].sums.end(),0ULL)==101);
 s.save();
}
