const state={page:1,pageSize:15,total:0};
const $=s=>document.querySelector(s);
const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const toast=message=>{const el=$("#toast");el.textContent=message;el.classList.add("show");setTimeout(()=>el.classList.remove("show"),2600)};
async function api(url,options={}){const response=await fetch(url,options);if(!response.ok){let detail=response.statusText;try{detail=(await response.json()).detail||detail}catch{}throw new Error(detail)}return response.status===204?null:response.json()}

function initChart(id,option){if(!window.echarts)return;const element=document.getElementById(id);const chart=echarts.getInstanceByDom(element)||echarts.init(element);chart.setOption(option,true);window.addEventListener("resize",()=>chart.resize())}
const axis={axisLine:{lineStyle:{color:"#29405d"}},axisLabel:{color:"#8296b2"},splitLine:{lineStyle:{color:"#172941"}}};
async function loadStats(){
  const data=await api("/api/stats"),s=data.summary;
  $("#total").textContent=s.total.toLocaleString();$("#highRisk").textContent=s.high_risk.toLocaleString();
  $("#negative").textContent=s.negative.toLocaleString();$("#countriesCount").textContent=s.companies;
  const tooltip={trigger:"axis",backgroundColor:"#102039",borderColor:"#2a4565",textStyle:{color:"#eaf1fb"}};
  const dates=[...data.trend.map(x=>x.date),...data.forecast.map(x=>x.date)];
  initChart("trendChart",{tooltip,legend:{top:0,textStyle:{color:"#8799b4"}},grid:{left:45,right:25,top:36,bottom:35},xAxis:{...axis,type:"category",data:dates},yAxis:[{...axis,type:"value"},{...axis,type:"value",max:100}],series:[
    {name:"事件量",type:"bar",data:[...data.trend.map(x=>x.count),...data.forecast.map(()=>null)],itemStyle:{color:"#2f7fd8",borderRadius:[3,3,0,0]}},
    {name:"风险指数",type:"line",yAxisIndex:1,smooth:true,data:[...data.trend.map(x=>x.risk),...data.forecast.map(()=>null)],symbol:"none",lineStyle:{color:"#36d7c7",width:3},areaStyle:{color:"#36d7c722"}},
    {name:"未来7日预测",type:"line",yAxisIndex:1,smooth:true,data:[...data.trend.map((x,i)=>i===data.trend.length-1?x.risk:null),...data.forecast.map(x=>x.risk)],symbol:"none",lineStyle:{color:"#ff9f43",width:2,type:"dashed"}}]});
  const colors={"negative":"#ff5c78","neutral":"#4b8eff","positive":"#36d7c7","pending":"#8799b4"};
  initChart("sentimentChart",{tooltip:{trigger:"item"},legend:{bottom:0,textStyle:{color:"#8799b4"}},series:[{type:"pie",radius:["50%","72%"],label:{show:false},data:data.sentiments.map(x=>({...x,itemStyle:{color:colors[x.name]||"#8799b4"}}))}]});
  initChart("companyChart",{tooltip,grid:{left:110,right:20,top:15,bottom:20},xAxis:{...axis,type:"value"},yAxis:{...axis,type:"category",inverse:true,data:data.companies.map(x=>x.name)},series:[{type:"bar",data:data.companies.map(x=>x.value),itemStyle:{color:"#4b8eff",borderRadius:[0,4,4,0]}}]});
  initChart("categoryChart",{tooltip,grid:{left:55,right:20,top:20,bottom:55},xAxis:{...axis,type:"category",axisLabel:{color:"#8296b2",rotate:20},data:data.categories.map(x=>x.name)},yAxis:{...axis,type:"value"},series:[{type:"bar",data:data.categories.map(x=>x.value),itemStyle:{color:"#36d7c7",borderRadius:[4,4,0,0]}}]});
}
async function loadFilters(){const names=await api("/api/company/list");const options=names.map(x=>`<option value="${esc(x)}">${esc(x)}</option>`).join("");$("#companyFilter").insertAdjacentHTML("beforeend",options)}
function riskClass(score){return score>=70?"high":score>=50?"medium":"low"}
function sentimentName(value){return {negative:"负面",neutral:"中性",positive:"正面",pending:"待分析"}[value]||value}
async function loadOpinions(reset=false){
  if(reset)state.page=1;
  const params=new URLSearchParams({page:state.page,page_size:state.pageSize,keyword:$("#keyword").value,company:$("#companyFilter").value,sentiment:$("#sentiment").value,min_risk:$("#risk").value});
  const data=await api(`/api/opinions?${params}`);state.total=data.total;
  $("#resultCount").textContent=`共 ${data.total.toLocaleString()} 条匹配记录`;
  $("#opinionRows").innerHTML=data.items.map(x=>`<tr data-id="${x.id}">
    <td><span class="risk ${riskClass(x.risk_score)}">${Math.round(x.risk_score)}</span></td>
    <td><div class="news-title">${esc(x.title)}<small>${esc(x.source)}</small></div></td>
    <td>${esc(x.company)||"—"}</td><td><span class="pill">${esc(x.risk_category)}</span></td>
    <td>${sentimentName(x.sentiment)}</td><td>${new Date(x.published_at).toLocaleDateString("zh-CN")}</td></tr>`).join("");
  const pages=Math.max(1,Math.ceil(data.total/state.pageSize));$("#pageInfo").textContent=`第 ${state.page} / ${pages} 页`;
  $("#prevBtn").disabled=state.page<=1;$("#nextBtn").disabled=state.page>=pages;
  document.querySelectorAll("#opinionRows tr").forEach(row=>row.addEventListener("click",()=>showDetail(row.dataset.id)));
}
async function showDetail(id){
  const x=await api(`/api/opinions/${id}`);
  $("#detailContent").innerHTML=`<p class="eyebrow">RISK SCORE ${Math.round(x.risk_score)}</p><h2>${esc(x.title)}</h2>
    <div class="detail-meta">${esc(x.company)||"—"} · ${esc(x.source)} · ${new Date(x.published_at).toLocaleString("zh-CN")}</div>
    <div class="detail-box"><b>中文摘要</b><p>${esc(x.chinese_summary||x.summary||"暂无摘要")}</p></div>
    <div class="detail-box"><b>危机信号</b><p>${esc(x.crisis_signal||"暂未发现明确危机信号")}</p></div>
    <div class="detail-box"><b>应对建议</b><p>${esc(x.recommendation||"持续监测")}</p></div>
    <p><span class="pill">${esc(x.risk_category)}</span>　分析引擎：${esc(x.analyzed_by)}</p>
    <div class="detail-actions">
      <a href="${esc(x.url)}" target="_blank" rel="noopener" class="secondary action-link">查看原始报道 ↗</a>
      <button class="secondary" id="detailShareBtn">分享到微博</button>
    </div>`;
  $("#detailDialog").showModal();
  $("#detailShareBtn").onclick=async()=>{
    try{
      const res=await api(`/api/share/weibo?opinion_id=${id}`);
      window.open(res.share_url,"_blank","noopener");
    }catch(err){toast(err.message)}
  };
}
async function refresh(){try{await Promise.all([loadStats(),loadOpinions()]);$("#updatedAt").textContent=`同步于 ${new Date().toLocaleTimeString("zh-CN")}`}catch(e){toast(e.message)}}
$("#keyword").addEventListener("input",(()=>{let timer;return()=>{clearTimeout(timer);timer=setTimeout(()=>loadOpinions(true),350)}})());
["companyFilter","sentiment","risk"].forEach(id=>$(`#${id}`).onchange=()=>loadOpinions(true));
$("#prevBtn").onclick=()=>{state.page--;loadOpinions()};$("#nextBtn").onclick=()=>{state.page++;loadOpinions()};
loadFilters().then(refresh).catch(e=>toast(e.message));

let lastCompanyReport=null;
async function loadCompanySuggestions(){try{const names=await api("/api/company/list");$("#companySuggestions").innerHTML=names.map(n=>`<option value="${esc(n)}"></option>`).join("")}catch{}}
function riskLevelClass(level){return level==="高危"?"high":level==="中等"?"medium":"low"}
function alertLevelClass(level){return level==="critical"?"warn":level==="high"?"warn":"ok"}
function renderCompanyAlerts(alerts){
  if(!alerts){$("#companyAlertsPanel").classList.add("hidden");return}
  $("#companyAlertsPanel").classList.remove("hidden");
  $("#companyAlertLevel").textContent=alerts.level_label;
  $("#companyAlertLevel").className=`status-pill ${alertLevelClass(alerts.level)}`;
  $("#companyAlertBriefing").textContent=alerts.briefing+(alerts.source==="ai"?"（AI 生成）":alerts.count?"（规则引擎生成）":"");
  $("#companyAlertRows").innerHTML=alerts.items.map(o=>`<tr>
    <td><span class="risk ${riskClass(o.risk_score)}">${Math.round(o.risk_score)}</span></td>
    <td><a href="${esc(o.url)}" target="_blank" rel="noopener" class="news-title">${esc(o.title)}</a></td>
    <td>${esc(o.crisis_signal)||"—"}</td><td>${esc(o.recommendation)||"—"}</td>
    <td>${new Date(o.published_at).toLocaleDateString("zh-CN")}</td></tr>`).join("")
    ||`<tr><td colspan="5" class="faq-empty">暂无触发预警阈值（≥${alerts.threshold}分）的舆情</td></tr>`;
  $("#companyResultAlertCount").textContent=`预警 ${alerts.count} 条`;
}
function renderCompanyReport(report){
  lastCompanyReport=report;
  $("#companyEmpty").classList.add("hidden");
  $("#companyResult").classList.remove("hidden");
  $("#companyResultName").textContent=report.company.name;
  if(!report.found){
    $("#companyResultPeriod").style.display="none";
    $("#companyResultTopCategory").style.display="none";
    $("#companyResultAlertCount").style.display="none";
    $("#companySentimentBadge").style.background="";
    $("#companySentimentLabel").textContent="暂无数据";
    $("#companySummaryText").textContent=report.summary_text;
    ["companyTotal","companyRiskScore","companyRiskLevel","companyRiskTopics"].forEach(id=>$(`#${id}`).textContent="—");
    $("#companyKeywords").innerHTML="";$("#companyArticleRows").innerHTML="";
    $("#companyIntensityFill").style.width="0%";$("#companyIntensityLabel").textContent="";
    renderCompanyAlerts(null);
    initChart("companyTrendChart",{series:[]});
    return;
  }
  $("#companyResultPeriod").style.display="";
  $("#companyResultTopCategory").style.display="";
  $("#companyResultAlertCount").style.display="";
  $("#companyResultPeriod").textContent=`${report.period.start.slice(0,10)} ~ ${report.period.end.slice(0,10)}`;
  $("#companyResultTopCategory").textContent=`主要类别：${report.risk.top_category}`;
  $("#companySentimentBadge").style.background=`${report.sentiment.color}22`;
  $("#companySentimentBadge").style.borderColor=`${report.sentiment.color}55`;
  $("#companySentimentLabel").textContent=report.sentiment.dominant_label;
  $("#companySentimentLabel").style.color=report.sentiment.color;
  $("#companySummaryText").textContent=report.summary_text;
  $("#companyTotal").textContent=report.overview.total.toLocaleString();
  $("#companyRiskScore").textContent=report.risk.average_score.toFixed(1);
  $("#companyRiskLevel").textContent=report.risk.level;
  $("#companyRiskLevel").className=`risk-level ${riskLevelClass(report.risk.level)}`;
  $("#companyRiskTopics").textContent=report.overview.risk_topics;
  renderCompanyAlerts(report.alerts);
  $("#companyIntensityFill").style.width=`${report.risk.intensity_percent}%`;
  $("#companyIntensityLabel").textContent=`风险强度 ${report.risk.intensity_percent}% · 主要类别：${report.risk.top_category}`;
  const maxKeyword=Math.max(1,...report.keywords.map(k=>k.count));
  $("#companyKeywords").innerHTML=report.keywords.map(k=>`<span class="keyword-chip" style="font-size:${12+Math.round((k.count/maxKeyword)*10)}px">${esc(k.word)}<sup>${k.count}</sup></span>`).join("")||"<small>暂无足够数据提取关键词</small>";
  const tooltip={trigger:"axis",backgroundColor:"#102039",borderColor:"#2a4565",textStyle:{color:"#eaf1fb"}};
  initChart("companyTrendChart",{tooltip,legend:{top:0,textStyle:{color:"#8799b4"}},grid:{left:45,right:25,top:36,bottom:35},xAxis:{...axis,type:"category",data:report.trend.map(x=>x.date)},yAxis:[{...axis,type:"value"},{...axis,type:"value",max:100}],series:[
    {name:"事件量",type:"bar",data:report.trend.map(x=>x.count),itemStyle:{color:"#2f7fd8",borderRadius:[3,3,0,0]}},
    {name:"风险指数",type:"line",yAxisIndex:1,smooth:true,data:report.trend.map(x=>x.risk),symbol:"none",lineStyle:{color:"#36d7c7",width:3},areaStyle:{color:"#36d7c722"}}]});
  $("#companyArticleRows").innerHTML=report.top_opinions.map(o=>`<tr><td><span class="risk ${riskClass(o.risk_score)}">${Math.round(o.risk_score)}</span></td>
    <td><a href="${esc(o.url)}" target="_blank" rel="noopener" class="news-title">${esc(o.title)}</a></td>
    <td>${esc(o.source)}<br><small>${esc(o.risk_category)}</small></td>
    <td>${sentimentName(o.sentiment)}</td><td>${new Date(o.published_at).toLocaleDateString("zh-CN")}</td></tr>`).join("");
}
$("#companyForm").addEventListener("submit",async e=>{
  e.preventDefault();
  const name=$("#companyName").value.trim();
  if(!name)return;
  const button=e.target.querySelector("button");button.disabled=true;button.textContent="分析中…";
  try{
    const report=await api("/api/company/report",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({name})});
    renderCompanyReport(report);
  }catch(err){toast(err.message)}finally{button.disabled=false;button.textContent="分析"}
});
$("#companyShareBtn").onclick=()=>{
  if(!lastCompanyReport)return;
  const text=`【企业出海舆情分析】${lastCompanyReport.company.name} ${lastCompanyReport.summary_text}`;
  const url=`https://service.weibo.com/share/share.php?title=${encodeURIComponent(text)}&url=${encodeURIComponent(location.href)}`;
  window.open(url,"_blank","noopener");
};
$("#companyPdfBtn").onclick=()=>{
  if(!lastCompanyReport)return;
  const r=lastCompanyReport;
  const win=window.open("","_blank");
  win.document.write(`<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${esc(r.company.name)} 企业舆情分析报告</title>
    <style>body{font-family:"PingFang SC","Microsoft YaHei",sans-serif;padding:32px;color:#1a2540}h1{margin-bottom:4px}table{width:100%;border-collapse:collapse;margin-top:12px}
    th,td{border:1px solid #ddd;padding:6px 8px;font-size:13px;text-align:left}th{background:#f3f5f9}.tag{display:inline-block;background:#eef1f8;border-radius:6px;padding:2px 8px;margin-right:6px;font-size:12px}</style></head>
    <body><h1>${esc(r.company.name)} 企业出海舆情分析报告</h1>
    <p><span class="tag">生成时间：${new Date(r.generated_at).toLocaleString("zh-CN")}</span></p>
    <p>${esc(r.summary_text)}</p>
    ${r.found?`<h3>核心指标</h3><table><tr><th>舆情总量</th><th>平均风险分</th><th>风险舆情等级</th><th>主要情感</th><th>主要风险类别</th></tr>
    <tr><td>${r.overview.total}</td><td>${r.risk.average_score}</td><td>${esc(r.risk.level)}</td><td>${esc(r.sentiment.dominant_label)}</td><td>${esc(r.risk.top_category)}</td></tr></table>
    <h3>风险预警（${esc(r.alerts.level_label)}，共 ${r.alerts.count} 条）</h3><p>${esc(r.alerts.briefing)}</p>
    ${r.alerts.items.length?`<table><tr><th>标题</th><th>风险分</th><th>危机信号</th><th>应对建议</th><th>发布时间</th></tr>
    ${r.alerts.items.map(o=>`<tr><td>${esc(o.title)}</td><td>${Math.round(o.risk_score)}</td><td>${esc(o.crisis_signal)}</td><td>${esc(o.recommendation)}</td><td>${new Date(o.published_at).toLocaleDateString("zh-CN")}</td></tr>`).join("")}
    </table>`:""}
    <h3>关键词</h3><p>${r.keywords.map(k=>esc(k.word)+"("+k.count+")").join("、")||"暂无"}</p>
    <h3>相关舆情明细</h3><table><tr><th>标题</th><th>来源</th><th>情感</th><th>风险分</th><th>发布时间</th></tr>
    ${r.top_opinions.map(o=>`<tr><td>${esc(o.title)}</td><td>${esc(o.source)}</td><td>${sentimentName(o.sentiment)}</td><td>${Math.round(o.risk_score)}</td><td>${new Date(o.published_at).toLocaleDateString("zh-CN")}</td></tr>`).join("")}
    </table>`:""}
    </body></html>`);
  win.document.close();
  win.focus();
  setTimeout(()=>win.print(),300);
};
$("#companyName").addEventListener("input",()=>{
  const name=$("#companyName").value.trim();
  $("#companyExcelBtn").href=name?`/api/company/export.xlsx?${new URLSearchParams({name})}`:"#";
});
loadCompanySuggestions();

/* ---------- 系统设置 / 使用说明 / 帮助与支持 ---------- */
const DEFAULT_SETTINGS={deepseek_temperature:0.1,deepseek_max_tokens:1024,deepseek_timeout:60,alert_risk_threshold:70};
function fillSettingsForm(values){
  $("#setTemperature").value=values.deepseek_temperature;
  $("#setTemperatureOut").textContent=values.deepseek_temperature;
  $("#setMaxTokens").value=values.deepseek_max_tokens;
  $("#setTimeout").value=values.deepseek_timeout;
  $("#setThreshold").value=values.alert_risk_threshold;
  $("#setThresholdOut").textContent=values.alert_risk_threshold;
}
async function loadSettings(){
  try{
    const data=await api("/api/settings");
    fillSettingsForm(data.adjustable);
    const statusEl=$("#setDeepseekStatus");
    if(data.deepseek.configured){
      statusEl.textContent="已就绪";statusEl.className="status-pill ok";
    }else{
      statusEl.textContent="未配置（规则降级）";statusEl.className="status-pill warn";
    }
    $("#setDeepseekModel").textContent=data.deepseek.model?`模型：${data.deepseek.model}`:"";
  }catch(e){toast(e.message)}
}
$("#setTemperature").addEventListener("input",e=>{$("#setTemperatureOut").textContent=e.target.value});
$("#setThreshold").addEventListener("input",e=>{$("#setThresholdOut").textContent=e.target.value});
$("#settingsSaveBtn").onclick=async e=>{
  e.target.disabled=true;
  const payload={
    deepseek_temperature:parseFloat($("#setTemperature").value),
    deepseek_max_tokens:parseInt($("#setMaxTokens").value,10),
    deepseek_timeout:parseInt($("#setTimeout").value,10),
    alert_risk_threshold:parseInt($("#setThreshold").value,10),
  };
  try{
    const res=await api("/api/settings",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    fillSettingsForm(res.adjustable);
    toast("系统参数已保存并生效");
  }catch(err){toast(err.message)}finally{e.target.disabled=false}
};
$("#settingsResetBtn").onclick=()=>{fillSettingsForm(DEFAULT_SETTINGS);toast("已恢复默认值，点击“保存设置”生效")};

async function loadHelp(){
  try{
    const data=await api("/api/help/faq");
    renderGuide(data.guide);
    renderFaq(data.faq);
    $("#faqSearch").addEventListener("input",()=>{
      const kw=$("#faqSearch").value.trim().toLowerCase();
      renderFaq(data.faq.filter(item=>!kw||(item.q+item.a).toLowerCase().includes(kw)));
    });
  }catch(e){toast(e.message)}
}
function renderGuide(guide){
  $("#guideList").innerHTML=guide.map(g=>`<li><span class="guide-step">${esc(g.step)}</span><div><b>${esc(g.title)}</b><p>${esc(g.desc)}</p></div></li>`).join("");
}
function renderFaq(faq){
  $("#faqList").innerHTML=faq.length?faq.map((item,i)=>`<details class="faq-item"${i===0?" open":""}><summary>${esc(item.q)}</summary><p>${esc(item.a)}</p></details>`).join(""):'<p class="faq-empty">未匹配到相关问题，请更换关键词。</p>';
}
loadSettings();
loadHelp();

/* ---------- 侧边栏导航跟随滚动高亮 ---------- */
(function initScrollSpy(){
  const navLinks=[...document.querySelectorAll(".sidebar nav a[href^='#']")];
  const sections=[...document.querySelectorAll("main > [data-nav]")];
  if(!navLinks.length||!sections.length)return;
  const setActive=id=>navLinks.forEach(a=>a.classList.toggle("active",a.getAttribute("href")===`#${id}`));
  const visible=new Map();
  const observer=new IntersectionObserver(entries=>{
    entries.forEach(entry=>visible.set(entry.target,entry.isIntersecting?entry.intersectionRatio:0));
    let bestNav=null,bestRatio=0;
    for(const section of sections){
      const ratio=visible.get(section)||0;
      if(ratio>bestRatio){bestRatio=ratio;bestNav=section.dataset.nav}
    }
    if(bestNav)setActive(bestNav);
  },{rootMargin:"-15% 0px -55% 0px",threshold:[0,0.25,0.5,0.75,1]});
  sections.forEach(section=>observer.observe(section));
  navLinks.forEach(a=>a.addEventListener("click",()=>setActive(a.getAttribute("href").slice(1))));
})();
