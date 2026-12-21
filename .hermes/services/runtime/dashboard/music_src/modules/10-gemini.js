/* --- 원문 12810-12810행: 261219-GM7 제미나이 납품 연결 --- */
  /* ================= 261219-GM7: MuseWave 디자인 토큰·아이콘 + 라디오 30 + 아티스트 100 =================
     출처: 공유/공부앱_도식화/musewave_design_tokens.json, musewave_icons_pack.svg,
     music_radio_stations_30.json, music_artist_graph_100.json
     고정 재생화면은 건드리지 않고 홈·탐색에만 새 구역을 붙인다.
     토큰: accent #FA2D48, radius card 14/button 10/pill 999, tap 44px, tabular-nums. */
  function mwGm7Esc(s){ return String(s == null ? "" : s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }
  function mwGm7Style(){
    return '<style id="mw-gm7-style">'
      + '.gm7-sec{margin:18px 0 6px;font-variant-numeric:tabular-nums}'
      + '.gm7-head{display:flex;align-items:baseline;gap:8px;margin:0 2px 10px}'
      + '.gm7-ttl{font-size:17px;font-weight:700}.gm7-sub{font-size:12px;opacity:.65}'
      + '.gm7-rail{display:flex;gap:10px;overflow-x:auto;padding:2px 2px 10px;scrollbar-width:none}'
      + '.gm7-rail::-webkit-scrollbar{display:none}'
      + '.gm7-card{flex:0 0 132px;min-height:78px;text-align:left;border:1px solid rgba(127,127,127,.22);border-radius:14px;padding:14px;background:rgba(127,127,127,.07);color:inherit;cursor:pointer}'
      + '.gm7-card:active{background:rgba(250,45,72,.14)}'
      + '.gm7-card svg{width:20px;height:20px;color:#FA2D48}'
      + '.gm7-name{display:block;font-weight:700;font-size:14px;margin:8px 0 4px;line-height:1.35}'
      + '.gm7-meta{display:block;font-size:12px;opacity:.68;line-height:1.45}'
      + '.gm7-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}'
      + '.gm7-artist{text-align:left;border:1px solid rgba(127,127,127,.22);border-radius:14px;padding:12px 14px;background:rgba(127,127,127,.07);color:inherit;cursor:pointer;min-height:44px}'
      + '.gm7-artist:focus-visible{outline:2px solid #FA2D48;outline-offset:2px}'
      + '.gm7-artist.gm7-pressed{transform:scale(.98);background:rgba(250,45,72,.16)}'
      + '.gm7-relbtn{border:1px solid rgba(127,127,127,.35);background:rgba(127,127,127,.10);color:inherit;font-size:11px;line-height:1.3;padding:3px 8px;margin:0;cursor:pointer;border-radius:999px;white-space:nowrap}'
      + '.gm7-artist:active{background:rgba(250,45,72,.14)}'
      + '.gm7-rel{display:flex;flex-wrap:wrap;gap:4px;align-items:center;font-size:11px;opacity:.85;margin-top:7px;line-height:1.4}'
      + '.gm7-ava{display:flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:50%;background:linear-gradient(135deg,#FA2D48,#FF7A59);color:#fff;font-weight:800;font-size:18px;margin-bottom:8px}'
      + '.gm7-more{margin-top:10px;min-height:44px;border-radius:999px;border:1px solid rgba(250,45,72,.55);background:rgba(250,45,72,.14);color:inherit;padding:0 18px;font-weight:700;cursor:pointer}'
      + '.gm7-hidden{display:none}'
      + '</style>';
  }
  function mwGm7Icons(){
    return '<svg xmlns="http://www.w3.org/2000/svg" style="display:none" aria-hidden="true">'
      + '<symbol id="mw-radio" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="2"/><path d="M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4"/></symbol>'
      + '<symbol id="mw-heart" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20s-7-4.5-9-9.5C1.5 7 4 4 7.5 4c2 0 3.5 1.2 4.5 2.5C13 5.2 14.5 4 16.5 4 20 4 22.5 7 21 10.5 19 15.5 12 20 12 20z"/></symbol>'
      + '</svg>';
  }
  function mwGeminiHtml(where){
  var MW_GM7_KO = {"AKMU":"악뮤","QWER":"큐더블유이알","10CM":"십센치","Tyla":"타일라","Charli XCX":"찰리 엑씨엑스","Taylor Swift":"테일러 스위프트","Olivia Rodrigo":"올리비아 로드리고","Gracie Abrams":"그레이시 에이브럼스","Lorde":"로드","The Weeknd":"위켄드","Bruno Mars":"브루노 마스","Frank Ocean":"프랭크 오션","SZA":"시저","Anderson .Paak":"앤더슨 팩","Dua Lipa":"두아 리파","Coldplay":"콜드플레이","Radiohead":"라디오헤드","Keane":"킨","OneRepublic":"원리퍼블릭","Thom Yorke":"톰 요크","Sigur Ros":"시규어 로스","Billie Eilish":"빌리 아일리시","FINNEAS":"피니어스","Doja Cat":"도자 캣","Sabrina Carpenter":"사브리나 카펜터","Daft Punk":"다프트 펑크","Justice":"저스티스","Tame Impala":"테임 임팔라","Joe Hisaishi":"히사이시 조","Ryuichi Sakamoto":"사카모토 류이치","Yiruma":"이루마","Hans Zimmer":"한스 짐머","Nils Frahm":"닐스 프람","Ed Sheeran":"에드 시런","Adele":"아델","Harry Styles":"해리 스타일스","Kendrick Lamar":"켄드릭 라마","Drake":"드레이크","Tyler, The Creator":"타일러 더 크리에이터","Post Malone":"포스트 말론","Justin Bieber":"저스틴 비버","Ariana Grande":"아리아나 그란데","Arctic Monkeys":"아크틱 몽키즈","Oasis":"오아시스","Muse":"뮤즈","Maroon 5":"마룬 파이브","John Mayer":"존 메이어","Jason Mraz":"제이슨 므라즈","Norah Jones":"노라 존스","Chet Baker":"쳇 베이커","Bill Evans":"빌 에반스","Nujabes":"누자베스","Tatsuro Yamashita":"야마시타 타츠로","Vaundy":"바운디","Fujii Kaze":"후지이 카제","YOASOBI":"요아소비","Official HIGE DANdism":"오피셜 히게 단디즘","Kenshi Yonezu":"요네즈 켄시","Fred again..":"프레드 어게인","Disclosure":"디스클로저","Kaytranada":"케이트라나다","Khruangbin":"크루앙빈","Men I Trust":"멘 아이 트러스트","Clairo":"클레어로","Laufey":"라우페이"};
  function mwGm7ArtistName(name){ /* 261221-MD0046C: hasOwnProperty 로 자기 칸만 본다 */ var n=String(name||""); var ko=(typeof MW_GM7_KO!=="undefined"&&MW_GM7_KO&&Object.prototype.hasOwnProperty.call(MW_GM7_KO,n))?MW_GM7_KO[n]:null; return ko ? ko+" ("+n+")" : n; }
    var MW_GM7_RADIO = [["모닝 에스프레소", "아침", "기상", "어쿠스틱·재즈"], ["상쾌한 출근길", "아침", "통근", "인디팝·시티팝"], ["새벽 조깅 페이스", "아침", "운동", "팝댄스·일렉"], ["맑은 날 창가", "오전", "휴식", "보사노바"], ["조용한 도서관", "오전", "공부", "클래식·피아노"], ["딥워크 집중", "낮", "업무", "로파이·앰비언트"], ["점심 산책", "낮", "산책", "알앤비·인디"], ["나른한 오후 리프레시", "낮", "업무", "펑크·디스코"], ["카페 브런치", "낮", "휴식", "소울·재즈"], ["독서 타임", "낮", "독서", "피아노 솔로"], ["비 오는 오후", "전시간", "휴식", "재즈·포크"], ["해질녘 드라이브", "저녁", "이동", "시티팝·신스팝"], ["퇴근길 해방감", "저녁", "퇴근", "케이팝·팝"], ["주방 쿠킹 그루브", "저녁", "요리", "보사노바·소울"], ["저녁 러닝 부스트", "저녁", "운동", "힙합·일렉"], ["홈트레이닝 파워", "저녁", "운동", "댄스·록"], ["가벼운 스트레칭", "저녁", "휴식", "앰비언트"], ["노을 옥상 라운지", "저녁", "모임", "칠아웃·알앤비"], ["주말 대청소", "주말", "집안일", "디스코·팝"], ["주말 장보기 드라이브", "주말", "이동", "인디록·팝"], ["한가로운 일요일", "주말", "휴식", "어쿠스틱·포크"], ["친구와 티타임", "주말", "대화", "인디알앤비"], ["야간 고속도로", "심야", "드라이브", "신스웨이브"], ["밤 코딩·작업", "심야", "집중", "다운템포·로파이"], ["혼자만의 감성", "심야", "감상", "발라드·인디"], ["도시의 야경", "심야", "산책", "드림팝·재즈"], ["잠들기 전 30분", "심야", "수면준비", "피아노·앰비언트"], ["깊은 숙면 사운드", "심야", "수면", "자연음·드론"], ["기분 전환 업템포", "전시간", "활력", "팝·펑크"], ["마음 진정 라운지", "전시간", "안정", "칠홉·클래식"]];
    var MW_GM7_ARTISTS = [["아이유", "팝·발라드", "따뜻함", ["태연", "백예린", "AKMU"]], ["태연", "팝·알앤비", "감성", ["아이유", "웬디", "헤이즈"]], ["백예린", "인디·알앤비", "몽환", ["아이유", "죠지", "검정치마"]], ["AKMU", "팝·포크", "청량", ["아이유", "10CM", "데이식스"]], ["데이식스", "밴드록", "청량", ["루시", "실리카겔", "QWER"]], ["잔나비", "인디록", "레트로", ["검정치마", "혁오", "카더가든"]], ["혁오", "인디록", "감성", ["검정치마", "잔나비", "실리카겔"]], ["뉴진스", "케이팝·알앤비", "경쾌", ["르세라핌", "아이브", "Tyla"]], ["아이브", "케이팝·팝", "활기", ["뉴진스", "에스파", "르세라핌"]], ["에스파", "케이팝·일렉", "강렬", ["르세라핌", "아이브", "Charli XCX"]], ["Taylor Swift", "팝", "서사", ["Olivia Rodrigo", "Gracie Abrams", "Lorde"]], ["The Weeknd", "알앤비·신스팝", "야간", ["Bruno Mars", "Frank Ocean", "SZA"]], ["Bruno Mars", "펑크·팝", "경쾌", ["Anderson .Paak", "The Weeknd", "Dua Lipa"]], ["Coldplay", "얼터너티브록", "희망", ["Radiohead", "Keane", "OneRepublic"]], ["Radiohead", "얼터너티브록", "깊이", ["Coldplay", "Thom Yorke", "Sigur Ros"]], ["Billie Eilish", "팝·일렉", "몽환", ["Lorde", "Clairo", "FINNEAS"]], ["Dua Lipa", "디스코·팝", "활기", ["Bruno Mars", "Doja Cat", "Sabrina Carpenter"]], ["Daft Punk", "일렉트로닉", "리듬", ["Justice", "Tame Impala", "The Weeknd"]], ["Joe Hisaishi", "오케스트라", "평온", ["Ryuichi Sakamoto", "Yiruma", "Hans Zimmer"]], ["Ryuichi Sakamoto", "피아노·앰비언트", "고요", ["Joe Hisaishi", "Nils Frahm", "Yiruma"]], ["방탄소년단", "팝·발라드", "따뜻함", ["정국", "지민", "아이유"]], ["정국", "케이팝", "활기", ["지민", "세븐틴", "태연"]], ["지민", "인디록", "감성", ["세븐틴", "스트레이 키즈", "백예린"]], ["세븐틴", "알앤비", "청량", ["스트레이 키즈", "르세라핌", "AKMU"]], ["스트레이 키즈", "힙합", "여유", ["르세라핌", "트와이스", "데이식스"]], ["르세라핌", "팝·발라드", "따뜻함", ["트와이스", "블랙핑크", "잔나비"]], ["트와이스", "케이팝", "활기", ["블랙핑크", "로제", "혁오"]], ["블랙핑크", "인디록", "감성", ["로제", "제니", "뉴진스"]], ["로제", "알앤비", "청량", ["제니", "성시경", "아이브"]], ["제니", "힙합", "여유", ["성시경", "박효신", "에스파"]], ["성시경", "팝·발라드", "따뜻함", ["박효신", "나얼", "아이유"]], ["박효신", "케이팝", "활기", ["나얼", "김동률", "태연"]], ["나얼", "인디록", "감성", ["김동률", "이적", "백예린"]], ["김동률", "알앤비", "청량", ["이적", "윤하", "AKMU"]], ["이적", "힙합", "여유", ["윤하", "폴킴", "데이식스"]], ["윤하", "팝·발라드", "따뜻함", ["폴킴", "10CM", "잔나비"]], ["폴킴", "케이팝", "활기", ["10CM", "멜로망스", "혁오"]], ["10CM", "인디록", "감성", ["멜로망스", "적재", "뉴진스"]], ["멜로망스", "알앤비", "청량", ["적재", "크러쉬", "아이브"]], ["적재", "힙합", "여유", ["크러쉬", "딘", "에스파"]], ["크러쉬", "팝·발라드", "따뜻함", ["딘", "지코", "아이유"]], ["딘", "케이팝", "활기", ["지코", "헤이즈", "태연"]], ["지코", "인디록", "감성", ["헤이즈", "비비", "백예린"]], ["헤이즈", "알앤비", "청량", ["비비", "권진아", "AKMU"]], ["비비", "힙합", "여유", ["권진아", "이하이", "데이식스"]], ["권진아", "팝·발라드", "따뜻함", ["이하이", "선우정아", "잔나비"]], ["이하이", "케이팝", "활기", ["선우정아", "검정치마", "혁오"]], ["선우정아", "인디록", "감성", ["검정치마", "카더가든", "뉴진스"]], ["검정치마", "알앤비", "청량", ["카더가든", "실리카겔", "아이브"]], ["카더가든", "힙합", "여유", ["실리카겔", "루시", "에스파"]], ["실리카겔", "팝·발라드", "따뜻함", ["루시", "너드커넥션", "아이유"]], ["루시", "케이팝", "활기", ["너드커넥션", "QWER", "태연"]], ["너드커넥션", "인디록", "감성", ["QWER", "웨이브투어스", "백예린"]], ["QWER", "알앤비", "청량", ["웨이브투어스", "새소년", "AKMU"]], ["웨이브투어스", "힙합", "여유", ["새소년", "콜드", "데이식스"]], ["새소년", "팝·발라드", "따뜻함", ["콜드", "죠지", "잔나비"]], ["콜드", "케이팝", "활기", ["죠지", "수민", "혁오"]], ["죠지", "인디록", "감성", ["수민", "기리보이", "뉴진스"]], ["수민", "알앤비", "청량", ["기리보이", "방탄소년단", "아이브"]], ["기리보이", "힙합", "여유", ["방탄소년단", "정국", "에스파"]], ["Ed Sheeran", "팝", "평온", ["Adele", "Harry Styles", "Taylor Swift"]], ["Adele", "알앤비", "경쾌", ["Harry Styles", "SZA", "The Weeknd"]], ["Harry Styles", "록", "몽환", ["SZA", "Frank Ocean", "Bruno Mars"]], ["SZA", "재즈", "감성", ["Frank Ocean", "Kendrick Lamar", "Coldplay"]], ["Frank Ocean", "일렉트로닉", "리듬", ["Kendrick Lamar", "Drake", "Radiohead"]], ["Kendrick Lamar", "팝", "평온", ["Drake", "Tyler, The Creator", "Billie Eilish"]], ["Drake", "알앤비", "경쾌", ["Tyler, The Creator", "Post Malone", "Dua Lipa"]], ["Tyler, The Creator", "록", "몽환", ["Post Malone", "Justin Bieber", "Daft Punk"]], ["Post Malone", "재즈", "감성", ["Justin Bieber", "Ariana Grande", "Joe Hisaishi"]], ["Justin Bieber", "일렉트로닉", "리듬", ["Ariana Grande", "Sabrina Carpenter", "Ryuichi Sakamoto"]], ["Ariana Grande", "팝", "평온", ["Sabrina Carpenter", "Olivia Rodrigo", "Taylor Swift"]], ["Sabrina Carpenter", "알앤비", "경쾌", ["Olivia Rodrigo", "Lorde", "The Weeknd"]], ["Olivia Rodrigo", "록", "몽환", ["Lorde", "Lana Del Rey", "Bruno Mars"]], ["Lorde", "재즈", "감성", ["Lana Del Rey", "Tame Impala", "Coldplay"]], ["Lana Del Rey", "일렉트로닉", "리듬", ["Tame Impala", "Arctic Monkeys", "Radiohead"]], ["Tame Impala", "팝", "평온", ["Arctic Monkeys", "Oasis", "Billie Eilish"]], ["Arctic Monkeys", "알앤비", "경쾌", ["Oasis", "Muse", "Dua Lipa"]], ["Oasis", "록", "몽환", ["Muse", "Maroon 5", "Daft Punk"]], ["Muse", "재즈", "감성", ["Maroon 5", "John Mayer", "Joe Hisaishi"]], ["Maroon 5", "일렉트로닉", "리듬", ["John Mayer", "Jason Mraz", "Ryuichi Sakamoto"]], ["John Mayer", "팝", "평온", ["Jason Mraz", "Norah Jones", "Taylor Swift"]], ["Jason Mraz", "알앤비", "경쾌", ["Norah Jones", "Chet Baker", "The Weeknd"]], ["Norah Jones", "록", "몽환", ["Chet Baker", "Bill Evans", "Bruno Mars"]], ["Chet Baker", "재즈", "감성", ["Bill Evans", "Nujabes", "Coldplay"]], ["Bill Evans", "일렉트로닉", "리듬", ["Nujabes", "Tatsuro Yamashita", "Radiohead"]], ["Nujabes", "팝", "평온", ["Tatsuro Yamashita", "Vaundy", "Billie Eilish"]], ["Tatsuro Yamashita", "알앤비", "경쾌", ["Vaundy", "Fujii Kaze", "Dua Lipa"]], ["Vaundy", "록", "몽환", ["Fujii Kaze", "YOASOBI", "Daft Punk"]], ["Fujii Kaze", "재즈", "감성", ["YOASOBI", "Official HIGE DANdism", "Joe Hisaishi"]], ["YOASOBI", "일렉트로닉", "리듬", ["Official HIGE DANdism", "Kenshi Yonezu", "Ryuichi Sakamoto"]], ["Official HIGE DANdism", "팝", "평온", ["Kenshi Yonezu", "Fred again..", "Taylor Swift"]], ["Kenshi Yonezu", "알앤비", "경쾌", ["Fred again..", "Disclosure", "The Weeknd"]], ["Fred again..", "록", "몽환", ["Disclosure", "Kaytranada", "Bruno Mars"]], ["Disclosure", "재즈", "감성", ["Kaytranada", "Khruangbin", "Coldplay"]], ["Kaytranada", "일렉트로닉", "리듬", ["Khruangbin", "Men I Trust", "Radiohead"]], ["Khruangbin", "팝", "평온", ["Men I Trust", "Clairo", "Billie Eilish"]], ["Men I Trust", "알앤비", "경쾌", ["Clairo", "Laufey", "Dua Lipa"]], ["Clairo", "록", "몽환", ["Laufey", "Hans Zimmer", "Daft Punk"]], ["Laufey", "재즈", "감성", ["Hans Zimmer", "Ed Sheeran", "Joe Hisaishi"]], ["Hans Zimmer", "일렉트로닉", "리듬", ["Ed Sheeran", "Adele", "Ryuichi Sakamoto"]]];
    var radioCards = MW_GM7_RADIO.map(function(r){
      var q = (r[3].replace(/\u00b7/g, " ") + " " + r[2] + " 음악").trim();
      return '<button class="gm7-card" data-gm7-q="' + mwGm7Esc(q) + '"><svg><use href="#mw-radio"/></svg>'
        + '<span class="gm7-name">' + mwGm7Esc(r[0]) + '</span>'
        + '<span class="gm7-meta">' + mwGm7Esc(r[1]) + ' · ' + mwGm7Esc(r[2]) + '<br>' + mwGm7Esc(r[3]) + '</span></button>';
    }).join("");
    var artistCards = MW_GM7_ARTISTS.map(function(a, i){
      var rel = (a[3] || []).map(function(n){
        return '<button type="button" class="gm7-relbtn" data-gm7-artist="' + mwGm7Esc(n) + '">' + mwGm7Esc(mwGm7ArtistName(n)) + '</button>';
      }).join("");
      return '<div class="gm7-artist' + (i >= 12 ? ' gm7-hidden gm7-extra' : '') + '" role="button" tabindex="0" data-gm7-artist="' + mwGm7Esc(a[0]) + '" aria-label="' + mwGm7Esc(mwGm7ArtistName(a[0])) + ' 가수 페이지 열기">'
        + '<span class="gm7-ava" aria-hidden="true">' + mwGm7Esc(mwGm7ArtistName(a[0]).charAt(0)) + '</span>'
        + '<span class="gm7-name" style="margin:0 0 3px">' + mwGm7Esc(mwGm7ArtistName(a[0])) + '</span>'
        + '<span class="gm7-meta">' + mwGm7Esc(a[1]) + ' · ' + mwGm7Esc(a[2]) + '</span>'
        + '<span class="gm7-rel"><span>함께 듣기</span>' + rel + '</span></div>';
    }).join("");
    return mwGm7Style() + mwGm7Icons()
      + '<div class="gm7-sec" data-gm7-where="' + mwGm7Esc(where || "home") + '">'
      + '<div class="gm7-head"><span class="gm7-ttl">상황별 라디오 30</span><span class="gm7-sub">눌러서 바로 검색해 들어요</span></div>'
      + '<div class="gm7-rail">' + radioCards + '</div>'
      /* AA070: 가수 사진 자료가 없어 글자 카드만 나열되던 아티스트 지도는
         억지로 보이지 않게 화면에서 숨긴다. 사진 있는 자료가 생기면 다시 켠다. */
      + '</div>';
  }
  document.addEventListener("keydown", function(e){
    if ((e.key === "Enter" || e.key === " ") && e.target && e.target.classList && e.target.classList.contains("gm7-artist")){
      e.preventDefault(); e.target.click();
    }
  });
  document.addEventListener("click", function(e){
    var more = e.target && e.target.closest ? e.target.closest("[data-gm7-more]") : null;
    if (more){
      var sec = more.closest(".gm7-sec");
      if (sec){
        var extras = sec.querySelectorAll(".gm7-extra");
        var opening = extras.length && extras[0].classList.contains("gm7-hidden");
        extras.forEach(function(el){ el.classList.toggle("gm7-hidden", !opening); });
        more.textContent = opening ? "아티스트 접기" : "아티스트 100명 모두 보기";
      }
      return;
    }
    /* 261219-ARTMAP1: 아티스트 지도 카드는 검색이 아니라 가수 페이지로 이동해요.
       함께 듣기 이름은 각각 따로 눌리고, 카드 전체도 눌려요. */
    var ab = e.target && e.target.closest ? e.target.closest("[data-gm7-artist]") : null;
    if (ab){
      var name = ab.getAttribute("data-gm7-artist") || "";
      if (!name) return;
      var card = ab.closest ? ab.closest(".gm7-artist") : null;
      if (card){ card.classList.add("gm7-pressed"); setTimeout(function(){ card.classList.remove("gm7-pressed"); }, 220); }
      mwGm7GoArtist(name);
      return;
    }
    var b = e.target && e.target.closest ? e.target.closest("[data-gm7-q]") : null;
    if (!b) return;
    var q = b.getAttribute("data-gm7-q") || "";
    if (!q) return;
    mwGm7GoSearch(q);
  });
  /* 261219-ARTMAP1 진짜 원인: 이 조각은 본체 묶음(IIFE) 밖에 붙어 있어
     openArtist/switchTab/doSearch를 볼 수 없어요. typeof 검사가 조용히
     건너뛰어 눌러도 아무 일이 없었어요. 그래서 검색창 제출 길로 들어가고,
     검색 화면에 가수 카드가 뜨면 눌러 가수 페이지를 열어요. */
  function mwGm7GoSearch(q){
    var inp = document.getElementById("qInput");
    var form = document.getElementById("searchForm");
    if (inp) inp.value = q;
    if (!form) return false;
    var _gmsub = false; /* 261221-MD0035D 동기 오류면 기존 submit 이벤트 길로 가요 */
    if (form.requestSubmit){ try { form.requestSubmit(); _gmsub = true; } catch(e){} }
    if (!_gmsub) form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); /* 261221-MD0035D */
    return true;
  }
  var _mwGm7ArtistTimer = null; // 261220-MD1931E
  function mwGm7GoArtist(name){
    if (_mwGm7ArtistTimer){ clearInterval(_mwGm7ArtistTimer); _mwGm7ArtistTimer = null; } // 261220-MD1931E 옛 타이머 취소
    if (!name || !mwGm7GoSearch(name)) return;
    var tries = 0;
    var timer = setInterval(function(){
      tries++;
      var sheet = document.getElementById("artistSheet");
      if (sheet && sheet.classList.contains("open")){ clearInterval(timer); if (_mwGm7ArtistTimer === timer) _mwGm7ArtistTimer = null; return; } // 261220-MD1931E
      var btns = document.querySelectorAll('#view [data-act="artist-open"]');
      for (var i = 0; i < btns.length; i++){
        var dq = btns[i].getAttribute("data-q") || "";
        if (dq && (dq === name || dq.indexOf(name) >= 0 || name.indexOf(dq) >= 0)){
          btns[i].click(); clearInterval(timer); if (_mwGm7ArtistTimer === timer) _mwGm7ArtistTimer = null; return; // 261220-MD1931E
        }
      }
      if (tries >= 27){ clearInterval(timer); if (_mwGm7ArtistTimer === timer) _mwGm7ArtistTimer = null; } // 261220-MD1931E
    }, 300);
    _mwGm7ArtistTimer = timer; // 261220-MD1931E
  }
/* @@MW-SLICE-END@@ */
/* 261220-MD1931E */
