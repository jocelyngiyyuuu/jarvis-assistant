#pragma once
#include <cstring>
#include <cstdint>

enum class Operation { Ignore, Invalid, Set, Alarm, Cancel, Show };
inline Operation parseWake(const char *s, int &seconds) {
  if (!strcmp(s,"hủy lịch bật") || !strcmp(s,"huỷ lịch bật") || !strcmp(s,"hủy lịch mở máy")) return Operation::Cancel;
  if (!strcmp(s,"lịch bật") || !strcmp(s,"lịch mở máy")) return Operation::Show;
  const char *prefixes[]={"mở máy lúc","bật lúc","bật máy lúc"};
  bool match=false;
  for(auto p:prefixes) if(!strncmp(s,p,strlen(p))) { s+=strlen(p); match=true; break; }
  if(!match) return Operation::Ignore;
  auto spaces=[&]() { while(*s==' ') ++s; };
  auto number=[&]() {
    int n=0; int count=0;
    while(*s>='0' && *s<='9' && count<2) { n=n*10+*s++-'0'; ++count; }
    return count?n:-1;
  };
  spaces(); int hour=number(); spaces();
  if(hour<0 || hour>23 || (*s!='h' && *s!=':')) return Operation::Invalid;
  bool colon=*s++==':'; spaces();
  int minute=number();
  if(minute>59 || (colon && minute<0)) return Operation::Invalid;
  seconds=hour*3600+(minute<0?0:minute)*60;
  spaces();
  if(!*s) return Operation::Set;
  const char *alarms[]={"và bật báo thức","và mở báo thức","và mở ytb","và mở youtube","và mở ytb mở video báo thức và bật hết loa","báo thức"};
  for(auto a:alarms) if(!strcmp(s,a)) return Operation::Alarm;
  return Operation::Invalid;
}
inline int64_t nextWake(int64_t now, int seconds) {
  int64_t due=now-(now+7*3600)%86400+seconds;
  return due<=now?due+86400:due;
}
