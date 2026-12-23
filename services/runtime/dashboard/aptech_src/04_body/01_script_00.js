<script>
"use strict";
var KEY = "aptech.v1.state";

/* ---- 기본 목록: 지우 님이 실제로 쓰는 출석체크 (티켓 본문 기준) ---- */
var DEFAULT_CHECKINS = [
  {id:"gmarket", site:"지마켓", name:"출첵하고 캐시받기", reward:"캐시", time:"1분", url:"https://www.gmarket.co.kr"},
  {id:"auction", site:"옥션", name:"매일 플러스 퀴즈", reward:"캐시", time:"1분", url:"https://www.auction.co.kr"},
  {id:"aliexpress", site:"알리익스프레스", name:"PC 코인 출첵", reward:"코인", time:"1분", url:"https://ko.aliexpress.com"},
  {id:"seoulobba", site:"서울오빠", name:"출석체크", reward:"적립금", time:"1분", url:"https://www.seoulobba.com"},
  {id:"wconcept", site:"W컨셉", name:"출석체크", reward:"적립금", time:"1분", url:"https://www.wconcept.co.kr"},
  {id:"rodemfood", site:"로뎀푸드", name:"출석체크", reward:"적립금", time:"1분", url:"https://www.rodemfood.com"},
  {id:"prochymall", site:"프로쉬몰", name:"출석체크", reward:"적립금", time:"1분", url:"https://www.prochymall.com"},
  {id:"chilsung", site:"칠성몰", name:"주말 출석체크", reward:"적립금", time:"1분", url:"https://mall.chilsung.co.kr"},
  {id:"dasaja", site:"다사자", name:"출석체크", reward:"적립금", time:"1분", url:""},
  {id:"helloprice", site:"헬로프라이스", name:"출석체크", reward:"적립금", time:"1분", url:""},
  {id:"cleanlab", site:"크린랩몰", name:"출석체크", reward:"적립금", time:"1분", url:""},
  {id:"ableshop", site:"에이블샵", name:"출석체크", reward:"적립금", time:"1분", url:""},
  {id:"ckdhealth", site:"종근당건강몰", name:"출석체크", reward:"적립금", time:"1분", url:""},
  {id:"chefaecan", site:"셰프애찬", name:"12월 출석 댓글", reward:"적립금", time:"2분", url:""},
  {id:"cjthemarket", site:"CJ더마켓", name:"THE플레이", reward:"적립금", time:"1분", url:"https://www.cjthemarket.com"},
  {id:"dwhealth", site:"대상웰라이프몰", name:"적립 이벤트", reward:"적립금", time:"1분", url:""},
  {id:"troiarke", site:"트로이아르케", name:"적립 이벤트", reward:"적립금", time:"1분", url:""}
];
var PANELS = ["갤럽","티패널","헤이폴","키위","나우","패널퀸","두잇"];

function todayStr(){var d=new Date();return d.getFullYear()+"-"+pad(d.getMonth()+1)+"-"+pad(d.getDate());}
function _apNum(n){ if(typeof n==="number"&&isFinite(n)) return n; if(typeof n!=="string") return 0; var _s=n.replace(/,/g,"").trim(); return (/^-?\d+(\.\d+)?$/.test(_s))?Number(_s):0; } /* 261221-1510D 16진·지수 금액이 엉뚱한 금액으로 보임 방지, 실제 출첵 실행 아님 */ /* 261221-0447D */
function pad(n){var v=_apNum(n); if(!isFinite(v)) v=0; /* 261221-1730D 깨진 값이 NaN 자릿수로 보임 방지, 실제 출첵 실행 아님 */ v=Math.max(0,Math.floor(v)); return (v<10?"0":"")+v;}
function won(n){var v=_apNum(n); if(!isFinite(v)) v=0; /* 261221-1730D 뒤 조각 _apNum 재정의 NaN이 NaN원으로 보임 방지 */ return v.toLocaleString("ko-KR");}

function cleanItems(list){ /* 261220-1805D: 깨진 항목만 걸러 화면이 죽지 않게 */
  return Array.isArray(list)?list.filter(function(x){return x&&typeof x==="object"&&!Array.isArray(x);}):null;
}
function loadState(){
  var s=null;
  try{ s=JSON.parse(localStorage.getItem(KEY)||"null"); }catch(e){ s=null; }
  if(!s||typeof s!=="object"||Array.isArray(s)){ s={}; }
  s.checkins=cleanItems(s.checkins);
  if(!s.checkins){ s.checkins=DEFAULT_CHECKINS.map(function(c){return Object.assign({},c,{doneDate:"",lastDone:""});}); } /* 261220-2326D 모두 지운 목록이 기본 목록으로 부활 방지(빈 배열은 그대로) */
  s.earnings=cleanItems(s.earnings)||[];
  s.surveys=cleanItems(s.surveys)||[];
  s.contests=cleanItems(s.contests)||[];
  s.referrals=cleanItems(s.referrals)||[];
  s.schedules=cleanItems(s.schedules);
  if(!s.schedules) s.schedules=[
    {id:"s1", when:"매일 08:30", what:"오늘 할 일 정리"},
    {id:"s2", when:"매일 11:00", what:"경품 이벤트 찾기"},
    {id:"s3", when:"매일 18:30", what:"설문 초대 확인"},
    {id:"s4", when:"매주 일요일", what:"주간 적립·환급·소멸 리포트"}
  ];
  return s;
}

function normalizeState(s){
  s = (s && typeof s === "object" && !Array.isArray(s)) ? s : {};
  s.checkins=cleanItems(s.checkins);
  if(!s.checkins){ s.checkins=DEFAULT_CHECKINS.map(function(c){return Object.assign({},c,{doneDate:"",lastDone:""});}); } /* 261220-2326D 모두 지운 목록이 기본 목록으로 부활 방지(빈 배열은 그대로) */
  s.earnings=cleanItems(s.earnings)||[];
  s.surveys=cleanItems(s.surveys)||[];
  s.contests=cleanItems(s.contests)||[];
  s.referrals=cleanItems(s.referrals)||[];
  s.schedules=cleanItems(s.schedules);
  if(!s.schedules) s.schedules=[];
  return s;
}
var S = loadState();

