let activePage = 'dashboard';
let activeTrack = 'development';
let categoriesMap = {};
let jobsCache = [];
let currentPage = 1;
let totalPages = 1;
let activeRunId = null;
let runPollTimer = null;
let runEventSource = null;
let lastRelevantCount = -1;
let runConsoleExpanded = true;
let activeConsoleTab = 'log';
let currentDrawerJobId = null;
let searchDebounceTimer = null;
let parsedResumePreview = null;

function esc(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function switchPage(page) {
  activePage = page;
  document.querySelectorAll('main > section').forEach(sec => sec.classList.add('hidden'));
  const target = document.getElementById(`page-${page}`);
  if (target) target.classList.remove('hidden');

  document.querySelectorAll('#mainNav .nav-tab').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.page === page);
  });

  if (page === 'dashboard') loadDashboardSummary();
  else if (page === 'discover') loadJobs(currentPage);
  else if (page === 'saved') loadSavedJobs();
  else if (page === 'tracker') loadTracker('all');
  else if (page === 'profile') loadProfileAndPrefs();
  else if (page === 'health') loadPlatformHealth();
  else if (page === 'accuracy') loadEvaluationReports();
  else if (page === 'settings') loadSettingsView();
}

async function initApp() {
  await loadCategories();
  await checkExistingActiveRun();
  await loadDashboardSummary();
  await loadJobs(1);
}

async function loadCategories() {
  const res = await fetch('/api/categories');
  categoriesMap = await res.json();
  populateCategorySelect();
  renderRolesPicker();
}

function populateCategorySelect() {
  const sel = document.getElementById('discoverCategorySelect');
  if (!sel) return;
  const entries = Object.values(categoriesMap).filter(
    c => activeTrack === 'all' || c.track === activeTrack
  );
  sel.innerHTML = `<option value="__track__">All ${activeTrack === 'all' ? '' : activeTrack.toUpperCase() + ' '}Categories</option>` +
    entries.map(c => `<option value="${esc(c.key)}">${esc(c.label)} (${c.roles.length})</option>`).join('');
  renderRolesPicker();
}

function onCategoryChanged() {
  renderRolesPicker();
}

function renderRolesPicker() {
  const container = document.getElementById('discoverRolesPicker');
  const sel = document.getElementById('discoverCategorySelect');
  if (!container || !sel) return;
  const val = sel.value;

  let roles = [];
  if (!val || val === '__track__') {
    Object.values(categoriesMap).forEach(c => {
      if (activeTrack === 'all' || c.track === activeTrack) roles.push(...c.roles);
    });
  } else if (categoriesMap[val]) {
    roles = [...categoriesMap[val].roles];
  }
  roles = [...new Set(roles)];

  container.innerHTML = roles.map((r, i) => `
    <label class="inline-flex items-center gap-1 bg-white border border-[#dcd6ce] rounded px-2 py-0.5 text-[11px] cursor-pointer">
      <input type="checkbox" class="role-checkbox" value="${esc(r)}" ${i < 5 ? 'checked' : ''}>
      <span>${esc(r)}</span>
    </label>
  `).join('');
}

function toggleAllRolesInCategory(checked) {
  document.querySelectorAll('.role-checkbox').forEach(cb => { cb.checked = checked; });
}

function selectTrack(track) {
  activeTrack = track;
  const map = { development: 'tabBtnDev', data: 'tabBtnData', all: 'tabBtnAll' };
  Object.entries(map).forEach(([k, id]) => {
    const el = document.getElementById(id);
    if (!el) return;
    if (k === track) {
      el.className = 'px-3 py-1.5 rounded text-xs font-semibold bg-[#161616] text-white';
    } else {
      el.className = 'px-3 py-1.5 rounded text-xs font-semibold text-[#5c5752]';
    }
  });
  populateCategorySelect();
  loadJobs(1);
}

function setSearchButtonRunning(isRunning) {
  const btn = document.getElementById('btnSearchTrack');
  const icon = document.getElementById('btnSearchTrackIcon');
  const label = document.getElementById('btnSearchTrackLabel');
  if (!btn || !icon || !label) return;
  btn.disabled = isRunning;
  if (isRunning) {
    icon.className = 'fa-solid fa-spinner animate-spin';
    label.textContent = 'Running Discovery...';
  } else {
    icon.className = 'fa-solid fa-magnifying-glass';
    label.textContent = 'Run Discovery Search';
  }
}

async function startSelectedSearchRun() {
  const platforms = [];
  if (document.getElementById('platLinkedIn').checked) platforms.push('linkedin');
  if (document.getElementById('platNaukri').checked) platforms.push('naukri');
  if (document.getElementById('platIndeed').checked) platforms.push('indeed');
  if (platforms.length === 0) {
    alert('Please select at least one platform (LinkedIn, Naukri, or Indeed).');
    return;
  }

  const customKw = document.getElementById('customQueryInput').value.trim();
  const checkedRoles = Array.from(document.querySelectorAll('.role-checkbox:checked')).map(cb => cb.value);
  const roles = customKw ? [customKw, ...checkedRoles] : checkedRoles;
  if (roles.length === 0) {
    alert('Select at least one role or enter a custom keyword.');
    return;
  }

  const catSel = document.getElementById('discoverCategorySelect').value;
  const categories = catSel === '__track__' ? [activeTrack] : [catSel];
  const loc = document.getElementById('discoverLocation').value.trim() || 'Hyderabad, Telangana, India';
  const searchFreshnessEl = document.getElementById('discoverFreshnessSelect');
  const hoursOld = searchFreshnessEl ? parseInt(searchFreshnessEl.value, 10) : 24;
  const elig = document.getElementById('filterEligibility').value;
  const minScore = parseInt(document.getElementById('filterScore').value, 10) || 70;

  setSearchButtonRunning(true);
  try {
    const res = await fetch('/api/search-runs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        platforms,
        categories,
        roles,
        locations: [loc],
        hours_old: hoursOld,
        is_remote: loc.toLowerCase().includes('remote'),
        fresher_only: elig === 'eligible',
        entry_level_only: elig !== 'all',
        min_score: minScore,
        results_wanted: 15,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      alert(data.error || 'Could not start search run');
      if (data.active_run) trackRun(data.active_run.id);
      else setSearchButtonRunning(false);
      return;
    }
    trackRun(data.id);
  } catch (err) {
    alert('Failed to start search: ' + err);
    setSearchButtonRunning(false);
  }
}

async function checkExistingActiveRun() {
  const res = await fetch('/api/search-runs?limit=1');
  const runs = await res.json();
  if (runs && runs[0] && ['queued', 'running'].includes(runs[0].status)) {
    setSearchButtonRunning(true);
    trackRun(runs[0].id);
  }
}

function trackRun(runId) {
  activeRunId = runId;
  lastRelevantCount = -1;
  document.getElementById('liveRunBanner').classList.remove('hidden');
  document.getElementById('btnDismissBanner').classList.add('hidden');
  document.getElementById('btnCancelActiveRun').classList.remove('hidden');
  if (runPollTimer) clearInterval(runPollTimer);
  if (runEventSource) {
    runEventSource.close();
    runEventSource = null;
  }

  pollRunStatus();
  if (typeof EventSource !== 'undefined') {
    runEventSource = new EventSource(`/api/search-runs/${runId}/stream`);
    runEventSource.onmessage = evt => {
      try {
        const run = JSON.parse(evt.data);
        if (!run.error) handleRunUpdate(run);
      } catch (_) {}
    };
    runEventSource.onerror = () => {
      if (runEventSource) {
        runEventSource.close();
        runEventSource = null;
      }
      if (!runPollTimer) {
        runPollTimer = setInterval(pollRunStatus, 1000);
      }
    };
  } else {
    runPollTimer = setInterval(pollRunStatus, 1000);
  }
}

async function pollRunStatus() {
  if (!activeRunId) return;
  const res = await fetch(`/api/search-runs/${activeRunId}`);
  if (!res.ok) return;
  const run = await res.json();
  handleRunUpdate(run);
}

function handleRunUpdate(run) {
  renderRunBanner(run);
  if (lastRelevantCount !== -1 && run.relevant_jobs_found > lastRelevantCount) {
    loadJobs(currentPage);
    loadDashboardSummary();
  }
  lastRelevantCount = run.relevant_jobs_found;

  if (['completed', 'cancelled', 'failed'].includes(run.status)) {
    if (runPollTimer) {
      clearInterval(runPollTimer);
      runPollTimer = null;
    }
    if (runEventSource) {
      runEventSource.close();
      runEventSource = null;
    }
    setSearchButtonRunning(false);
    document.getElementById('liveRunSpinner').classList.add('hidden');
    document.getElementById('btnCancelActiveRun').classList.add('hidden');
    document.getElementById('btnDismissBanner').classList.remove('hidden');
    loadDashboardSummary();
    loadJobs(1);
  }
}

function toggleRunConsoleDetails() {
  runConsoleExpanded = !runConsoleExpanded;
  const body = document.getElementById('liveRunConsoleBody');
  const btn = document.getElementById('btnToggleRunDetails');
  body.classList.toggle('hidden', !runConsoleExpanded);
  btn.textContent = runConsoleExpanded ? 'Hide Live Feed' : 'Show Live Feed';
}

function switchRunConsoleTab(tab) {
  activeConsoleTab = tab;
  const map = {
    log: ['consoleTabLog', 'consoleTabBtnLog'],
    tasks: ['consoleTabTasks', 'consoleTabBtnTasks'],
    matches: ['consoleTabMatches', 'consoleTabBtnMatches'],
  };
  Object.entries(map).forEach(([k, [panelId, btnId]]) => {
    document.getElementById(panelId).classList.toggle('hidden', k !== tab);
    document.getElementById(btnId).className = k === tab
      ? 'px-2.5 py-1 rounded font-semibold bg-[#161616] text-white'
      : 'px-2.5 py-1 rounded font-semibold text-[#5c5752]';
  });
}

function renderRunBanner(run) {
  document.getElementById('liveRunSpinner').classList.remove('hidden');
  document.getElementById('liveRunTitle').textContent = `Search Run ${run.id}`;
  document.getElementById('liveRunStatusBadge').textContent = run.status;
  document.getElementById('liveRunStageBadge').textContent = run.current_stage || run.status;
  document.getElementById('liveRunElapsed').textContent = `${run.elapsed_seconds}s`;
  document.getElementById('liveRunDetail').textContent = run.current_role
    ? `Active: ${run.current_platform} — ${run.current_role}`
    : `Completed ${run.completed_tasks}/${run.total_tasks} tasks (${run.failed_tasks} failed)`;
  document.getElementById('liveMetricTasks').textContent = `Tasks: ${run.completed_tasks}/${run.total_tasks}`;
  document.getElementById('liveMetricPages').textContent = `Pages: ${run.pages_retrieved}`;
  document.getElementById('liveMetricRaw').textContent = `Discovered: ${run.raw_jobs_discovered}`;
  document.getElementById('liveMetricValid').textContent = `Valid: ${run.valid_jobs_extracted}`;
  document.getElementById('liveMetricDups').textContent = `Duplicates: ${run.duplicates_detected}`;
  document.getElementById('liveMetricInelig').textContent = `Ineligible: ${run.ineligible_excluded}`;
  document.getElementById('liveMetricRelevant').textContent = `Relevant: ${run.relevant_jobs_found}`;
  document.getElementById('liveRunProgressBar').style.width = `${run.progress_pct || 0}%`;

  // Per-platform live pills
  const pStatus = run.platform_status || {};
  document.getElementById('livePlatformPills').innerHTML = Object.entries(pStatus).map(([plat, st]) => {
    let cls = 'bg-white border border-[#dcd6ce] text-[#161616]';
    if (st.status === 'searching') cls = 'bg-amber-100 border border-amber-300 text-amber-900';
    else if (['ok', 'partial'].includes(st.status)) cls = 'bg-emerald-100 border border-emerald-300 text-emerald-900';
    else if (['rate_limited', 'auth_required', 'extraction_failed', 'unavailable'].includes(st.status)) cls = 'bg-red-100 border border-red-300 text-red-900';
    return `<span class="badge ${cls}">${esc(plat)}: ${esc(st.status)} (${st.raw || 0})</span>`;
  }).join('');

  // Live Activity Log
  const logEl = document.getElementById('consoleTabLog');
  const events = run.events || [];
  logEl.innerHTML = events.map(ev => {
    let color = 'text-[#e5e0d8]';
    if (ev.level === 'error') color = 'text-red-400';
    else if (ev.level === 'warn') color = 'text-amber-300';
    else if (ev.level === 'success') color = 'text-emerald-300';
    return `<div class="${color}"><span class="text-[#8d857d]">[${esc(ev.ts)}]</span> ${esc(ev.message)}</div>`;
  }).join('') || '<div class="text-[#8d857d]">Waiting for search events...</div>';
  logEl.scrollTop = logEl.scrollHeight;

  // Completed Queries Table
  const tasks = run.tasks || [];
  document.getElementById('consoleTasksCount').textContent = tasks.length;
  document.getElementById('consoleTasksTableBody').innerHTML = tasks.map(t => `
    <tr class="border-b border-[#ece7e0]">
      <td class="py-1 pr-2 font-medium">${esc(t.role)} (${esc(t.location)})</td>
      <td class="py-1 pr-2">${esc(t.status)}</td>
      <td class="py-1 pr-2">${t.raw_count || 0}</td>
      <td class="py-1 pr-2">${t.duplicate_count || 0}</td>
      <td class="py-1 pr-2 font-semibold text-[#166534]">${t.relevant_count || 0}</td>
      <td class="py-1">${t.duration_seconds || 0}s</td>
    </tr>
  `).join('') || '<tr><td colspan="6" class="py-3 text-center text-[#5c5752]">No queries completed yet...</td></tr>';

  // Newly Matched Jobs Preview
  const matches = run.recent_matches || [];
  document.getElementById('consoleMatchesCount').textContent = matches.length;
  document.getElementById('consoleTabMatches').innerHTML = matches.map(m => `
    <div class="flex items-center justify-between gap-2 bg-[#faf8f5] border border-[#dcd6ce] rounded px-2.5 py-1.5 text-xs">
      <div>
        <span class="font-bold">${esc(m.title)}</span>
        <span class="text-[#5c5752]">— ${esc(m.company || 'Unknown')} (${esc(m.site)})</span>
      </div>
      <div class="flex items-center gap-2">
        <span class="badge bg-white border border-[#dcd6ce]">${m.relevance_score || 0}%</span>
        <button onclick="openJobDrawer('${esc(m.id)}')" class="text-[#e04f16] font-semibold">Inspect</button>
      </div>
    </div>
  `).join('') || '<div class="text-xs text-[#5c5752] py-2">Relevant matched jobs will appear here as each query completes...</div>';

  const warnEl = document.getElementById('liveRunWarnings');
  const errEntries = Object.entries(run.errors || {}).map(([k, v]) => `${k}: ${v.join('; ')}`);
  const combined = [...errEntries, ...(run.warnings || [])];
  if (combined.length > 0) {
    warnEl.classList.remove('hidden');
    warnEl.textContent = combined.slice(0, 3).join(' | ');
  } else {
    warnEl.classList.add('hidden');
  }
}

async function cancelActiveRun() {
  if (!activeRunId) return;
  await fetch(`/api/search-runs/${activeRunId}/cancel`, { method: 'POST' });
  await pollRunStatus();
}

function dismissRunBanner() {
  document.getElementById('liveRunBanner').classList.add('hidden');
}

async function loadDashboardSummary() {
  const res = await fetch('/api/dashboard-summary');
  const d = await res.json();
  document.getElementById('kpiTotal').textContent = d.total_jobs;
  document.getElementById('kpiNew24').textContent = d.newly_discovered_24h;
  document.getElementById('kpiEligible').textContent = d.eligible_jobs;
  document.getElementById('kpiHighMatch').textContent = d.high_match_jobs;
  document.getElementById('kpiSaved').textContent = d.saved_jobs;
  document.getElementById('kpiApplied').textContent = d.applied_jobs;
  document.getElementById('kpiInterviews').textContent = d.interviews;

  document.getElementById('distLinkedIn').textContent = d.platform_distribution.linkedin || 0;
  document.getElementById('distNaukri').textContent = d.platform_distribution.naukri || 0;
  document.getElementById('distIndeed').textContent = d.platform_distribution.indeed || 0;

  const tbody = document.getElementById('recentRunsTable');
  tbody.innerHTML = (d.recent_runs || []).map(r => `
    <tr class="border-b border-[#ece7e0]">
      <td class="py-2 pr-3 font-mono">${esc(r.id)}</td>
      <td class="py-2 pr-3 font-semibold">${esc(r.status)}</td>
      <td class="py-2 pr-3">${esc((r.selected_platforms || []).join(', '))}</td>
      <td class="py-2 pr-3">${r.completed_tasks}/${r.total_tasks}</td>
      <td class="py-2 pr-3">${r.raw_jobs_discovered} / ${r.relevant_jobs_found}</td>
      <td class="py-2">${r.elapsed_seconds}s</td>
    </tr>
  `).join('') || '<tr><td colspan="6" class="py-4 text-center text-[#5c5752]">No search runs recorded yet.</td></tr>';
}

function debouncedLoadJobs() {
  clearTimeout(searchDebounceTimer);
  searchDebounceTimer = setTimeout(() => loadJobs(1), 250);
}

async function loadJobs(page = 1) {
  currentPage = page;
  const params = new URLSearchParams({
    paginated: '1',
    page: String(page),
    page_size: '24',
    track: activeTrack,
    site: document.getElementById('filterSite').value,
    eligibility: document.getElementById('filterEligibility').value,
    hours_old: document.getElementById('filterFreshness').value,
    location: document.getElementById('filterLocation').value,
    min_score: document.getElementById('filterScore').value,
    availability: document.getElementById('filterAvailability').value,
    sort: document.getElementById('filterSort').value,
    search: document.getElementById('filterSearchInput').value.trim(),
  });

  const [res, allRes] = await Promise.all([
    fetch(`/api/jobs?${params.toString()}`),
    fetch('/api/jobs?min_score=0'),
  ]);
  const data = await res.json();
  const allJobs = await allRes.json();

  document.getElementById('countAll').textContent = allJobs.length;
  document.getElementById('countDev').textContent = allJobs.filter(j => j.track === 'development').length;
  document.getElementById('countData').textContent = allJobs.filter(j => j.track === 'data').length;

  jobsCache = data.items || [];
  totalPages = data.total_pages || 1;
  document.getElementById('jobsResultSummary').textContent = `Showing ${jobsCache.length} of ${data.total} jobs`;
  document.getElementById('pageIndicator').textContent = `Page ${data.page} of ${totalPages}`;
  document.getElementById('btnPrevPage').disabled = data.page <= 1;
  document.getElementById('btnNextPage').disabled = data.page >= totalPages;

  renderJobsGrid(jobsCache);
}

function changePage(delta) {
  const next = currentPage + delta;
  if (next >= 1 && next <= totalPages) loadJobs(next);
}

function resetDiscoverFilters() {
  document.getElementById('filterSearchInput').value = '';
  document.getElementById('filterSite').value = 'all';
  document.getElementById('filterEligibility').value = 'entry_level';
  document.getElementById('filterFreshness').value = 'all';
  document.getElementById('filterLocation').value = 'all';
  document.getElementById('filterScore').value = '70';
  document.getElementById('filterAvailability').value = 'all';
  document.getElementById('filterSort').value = 'score';
  loadJobs(1);
}

function eligibilityBadge(status) {
  if (status === 'eligible') return '<span class="badge badge-eligible">Eligible</span>';
  if (status === 'likely_eligible') return '<span class="badge badge-likely">Likely Eligible</span>';
  if (status === 'not_eligible') return '<span class="badge badge-ineligible">Not Eligible</span>';
  return '<span class="badge badge-review">Needs Review</span>';
}

function siteBadge(site) {
  if (site === 'linkedin') return '<span class="badge badge-linkedin">LinkedIn</span>';
  if (site === 'naukri') return '<span class="badge badge-naukri">Naukri</span>';
  return '<span class="badge badge-indeed">Indeed</span>';
}

function renderJobsGrid(items) {
  const grid = document.getElementById('jobsGrid');
  const empty = document.getElementById('jobsEmpty');
  if (!items || items.length === 0) {
    grid.innerHTML = '';
    grid.classList.add('hidden');
    empty.classList.remove('hidden');
    return;
  }
  empty.classList.add('hidden');
  grid.classList.remove('hidden');

  grid.innerHTML = items.map(j => {
    const score = j.relevance_score || 0;
    const isSaved = j.application_status === 'saved';
    return `
      <article class="panel p-4 flex flex-col justify-between gap-3">
        <div class="space-y-2">
          <div class="flex items-center justify-between gap-2">
            <div class="flex flex-wrap gap-1">${siteBadge(j.site)}${eligibilityBadge(j.eligibility_status)}</div>
            <span class="badge bg-[#faf8f5] border border-[#dcd6ce]">${score}/100</span>
          </div>
          <h3 class="font-bold text-sm leading-snug cursor-pointer hover:text-[#e04f16]" onclick="openJobDrawer('${esc(j.id)}')">
            ${esc(j.title)}
          </h3>
          <p class="text-xs font-semibold text-[#5c5752]">${esc(j.company || 'Unknown Company')}</p>
          <p class="text-xs text-[#5c5752]">${esc(j.location || 'Location Unknown')} • ${esc(j.work_mode || 'unknown')}</p>
          <p class="text-[11px] text-[#5c5752]">Posted: ${esc(j.date_posted || 'Unknown')} • Status: <strong>${esc(j.application_status || 'new')}</strong></p>
        </div>
        <div class="flex items-center justify-between gap-2 pt-2 border-t border-[#ece7e0]">
          <div class="flex gap-1.5">
            <button onclick="openJobDrawer('${esc(j.id)}')" class="btn-secondary px-2.5 py-1 text-[11px]">Details</button>
            <button onclick="quickSetStatus('${esc(j.id)}', '${isSaved ? 'new' : 'saved'}')" class="btn-secondary px-2.5 py-1 text-[11px]">
              ${isSaved ? 'Saved ✓' : 'Save'}
            </button>
            <button onclick="quickSetStatus('${esc(j.id)}', 'hidden')" class="btn-secondary px-2 py-1 text-[11px]" title="Hide job">Hide</button>
          </div>
          <a href="${esc(j.job_url)}" target="_blank" rel="noopener noreferrer" class="btn-primary px-3 py-1 text-[11px]">Apply ↗</a>
        </div>
      </article>
    `;
  }).join('');
}

async function quickSetStatus(jobId, status) {
  await fetch(`/api/applications/${encodeURIComponent(jobId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status }),
  });
  await loadJobs(currentPage);
  if (activePage === 'saved') await loadSavedJobs();
  if (activePage === 'tracker') await loadTracker('all');
}

async function openJobDrawer(jobId) {
  currentDrawerJobId = jobId;
  const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}`);
  if (!res.ok) return;
  const job = await res.json();
  renderJobDrawer(job);
  document.getElementById('jobDrawerBackdrop').classList.remove('hidden');
}

function closeJobDrawer() {
  document.getElementById('jobDrawerBackdrop').classList.add('hidden');
  currentDrawerJobId = null;
}

function renderJobDrawer(job) {
  document.getElementById('drawerBadges').innerHTML = `${siteBadge(job.site)} ${eligibilityBadge(job.eligibility_status)} <span class="badge bg-[#faf8f5] border border-[#dcd6ce]">Score: ${job.relevance_score || 0}/100</span>`;
  document.getElementById('drawerTitle').textContent = job.title || '';
  document.getElementById('drawerCompanyLoc').textContent = `${job.company || 'Unknown'} • ${job.location || 'Unknown'} (${job.work_mode || 'unknown'})`;
  document.getElementById('drawerExp').textContent = job.experience_range || (job.min_experience_years !== null && job.min_experience_years !== undefined ? `${job.min_experience_years}+ yrs` : 'Unknown');
  document.getElementById('drawerDate').textContent = job.date_posted || 'Unknown';
  document.getElementById('drawerAvail').textContent = job.availability_status || 'unknown';
  document.getElementById('drawerSalary').textContent = job.min_amount ? `${job.currency || ''} ${job.min_amount} - ${job.max_amount || ''}` : 'Not listed';
  document.getElementById('drawerApplyLink').href = job.job_url_direct || job.job_url || '#';

  const bd = job.score_breakdown_parsed || {};
  const matching = (bd.matching_skills || []).join(', ') || 'None detected';
  const missingReq = (bd.missing_required_skills || []).join(', ') || 'None';
  const reasons = (bd.reasons || []).map(r => `<li>${esc(r)}</li>`).join('');
  const warns = (bd.missing_info_warnings || []).map(w => `<li class="text-[#92400e]">${esc(w)}</li>`).join('');

  document.getElementById('drawerScoreBox').innerHTML = `
    <div class="flex justify-between text-xs font-bold">
      <span>Matching Breakdown (${job.relevance_score || 0}/100)</span>
      <span>Title ${bd.title_score ?? bd.role_score ?? 0} | Exp ${bd.experience_score ?? 0} | Skills ${bd.skills_score ?? 0} | Loc ${bd.location_score ?? 0} | Desc ${bd.description_score ?? 0} | Fresh ${bd.freshness_score ?? 0}</span>
    </div>
    <p class="text-xs"><strong>Eligibility:</strong> ${esc(job.eligibility_explanation || bd.eligibility_explanation || 'Needs review')}</p>
    <p class="text-xs"><strong>Matching Skills:</strong> ${esc(matching)}</p>
    <p class="text-xs"><strong>Missing Skills:</strong> ${esc(missingReq)}</p>
    <ul class="list-disc pl-4 text-[11px] space-y-0.5">${reasons}${warns}</ul>
  `;

  document.getElementById('drawerAppStatus').value = job.application_status || 'new';
  document.getElementById('drawerAppNotes').value = job.application_notes || '';
  document.getElementById('drawerInterviewDate').value = job.interview_date || '';
  document.getElementById('drawerFollowUpDate').value = job.follow_up_date || '';
  document.getElementById('drawerRecruiterName').value = job.recruiter_name || '';
  document.getElementById('drawerRecruiterContact').value = job.recruiter_contact || '';

  const sources = job.sources || [];
  document.getElementById('drawerSources').innerHTML = '<strong>Available Sources:</strong> ' + (
    sources.map(s => `<a href="${esc(s.job_url)}" target="_blank" class="underline text-[#e04f16] mr-2">${esc(s.site)}</a>`).join('') || 'Primary link only'
  );
  document.getElementById('drawerDescription').textContent = job.description || 'Description not fetched yet. Click "Fetch Description & Verify Availability" above.';
}

async function fetchDrawerJobDetails() {
  if (!currentDrawerJobId) return;
  const btn = document.getElementById('btnFetchDetails');
  btn.disabled = true;
  btn.textContent = 'Checking...';
  try {
    const res = await fetch(`/api/jobs/${encodeURIComponent(currentDrawerJobId)}/fetch-details`, { method: 'POST' });
    const job = await res.json();
    renderJobDrawer(job);
  } finally {
    btn.disabled = false;
    btn.innerHTML = '<i class="fa-solid fa-rotate mr-1"></i>Fetch Description &amp; Verify Availability';
  }
}

async function saveDrawerApplication() {
  if (!currentDrawerJobId) return;
  await fetch(`/api/applications/${encodeURIComponent(currentDrawerJobId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      status: document.getElementById('drawerAppStatus').value,
      notes: document.getElementById('drawerAppNotes').value,
      interview_date: document.getElementById('drawerInterviewDate').value || null,
      follow_up_date: document.getElementById('drawerFollowUpDate').value || null,
      recruiter_name: document.getElementById('drawerRecruiterName').value,
      recruiter_contact: document.getElementById('drawerRecruiterContact').value,
    }),
  });
  await loadJobs(currentPage);
  await loadDashboardSummary();
  alert('Application record saved.');
}

async function loadSavedJobs() {
  const res = await fetch('/api/applications?status=saved');
  const items = await res.json();
  const container = document.getElementById('savedJobsList');
  container.innerHTML = items.map(j => `
    <div class="panel p-4 flex flex-col justify-between gap-2">
      <div>
        <div class="flex justify-between items-center">${siteBadge(j.site)} <span class="badge bg-[#faf8f5] border border-[#dcd6ce]">${j.relevance_score}/100</span></div>
        <h3 class="font-bold text-sm mt-2 cursor-pointer hover:text-[#e04f16]" onclick="openJobDrawer('${esc(j.id)}')">${esc(j.title)}</h3>
        <p class="text-xs text-[#5c5752]">${esc(j.company)} • ${esc(j.location)}</p>
        ${j.notes ? `<p class="text-xs mt-2 bg-[#faf8f5] p-2 rounded">${esc(j.notes)}</p>` : ''}
      </div>
      <div class="flex justify-between items-center pt-2 border-t border-[#ece7e0]">
        <div class="flex gap-1.5">
          <button onclick="quickSetStatus('${esc(j.id)}', 'applied')" class="btn-secondary px-2.5 py-1 text-[11px]">Mark Applied</button>
          <button onclick="openJobDrawer('${esc(j.id)}')" class="btn-secondary px-2.5 py-1 text-[11px]">Edit Notes</button>
        </div>
        <a href="${esc(j.job_url)}" target="_blank" rel="noopener noreferrer" class="btn-primary px-3 py-1 text-[11px]">Apply ↗</a>
      </div>
    </div>
  `).join('') || '<div class="panel p-8 text-center text-xs text-[#5c5752] md:col-span-2">No saved jobs yet. Click "Save" on any job card in Discover Jobs.</div>';
}

async function loadTracker(status = 'all') {
  const [listRes, statsRes] = await Promise.all([
    fetch(`/api/applications?status=${encodeURIComponent(status)}`),
    fetch('/api/applications/stats'),
  ]);
  const items = await listRes.json();
  const stats = await statsRes.json();

  document.getElementById('trackerStatsRow').innerHTML = ['saved', 'applied', 'assessment', 'interview', 'offer', 'rejected'].map(s => `
    <div class="panel p-2.5"><div class="uppercase text-[10px] text-[#5c5752] font-bold">${s}</div><div class="text-lg font-bold">${stats[s] || 0}</div></div>
  `).join('');

  document.getElementById('trackerTableBody').innerHTML = items.map(j => `
    <tr class="border-b border-[#ece7e0]">
      <td class="p-3">
        <div class="font-bold cursor-pointer hover:text-[#e04f16]" onclick="openJobDrawer('${esc(j.id)}')">${esc(j.title)}</div>
        <div class="text-[#5c5752]">${esc(j.company)} • ${esc(j.site)}</div>
      </td>
      <td class="p-3 font-semibold">${j.relevance_score || 0}%</td>
      <td class="p-3">
        <select onchange="quickSetStatus('${esc(j.id)}', this.value)" class="input-field text-xs w-auto">
          ${['saved', 'applied', 'assessment', 'interview', 'offer', 'rejected', 'withdrawn', 'hidden'].map(st => `<option value="${st}" ${j.status === st ? 'selected' : ''}>${st}</option>`).join('')}
        </select>
      </td>
      <td class="p-3">${esc(j.applied_at || '—')}</td>
      <td class="p-3">${esc(j.interview_date || j.follow_up_date || '—')}</td>
      <td class="p-3 max-w-xs truncate">${esc(j.notes || '—')}</td>
      <td class="p-3"><button onclick="openJobDrawer('${esc(j.id)}')" class="btn-secondary px-2 py-1 text-[11px]">Manage</button></td>
    </tr>
  `).join('') || '<tr><td colspan="7" class="p-6 text-center text-[#5c5752]">No tracked applications for this status.</td></tr>';
}

async function loadProfileAndPrefs() {
  const [pRes, prRes] = await Promise.all([fetch('/api/profile'), fetch('/api/preferences')]);
  const prof = await pRes.json();
  const prefs = await prRes.json();
  document.getElementById('profName').value = prof.name || '';
  document.getElementById('profEmail').value = prof.email || '';
  document.getElementById('profExpYears').value = prof.experience_years ?? 0.5;
  document.getElementById('profExpLabel').value = prof.experience_label || 'Fresher / 0-1 year';
  document.getElementById('profGradYear').value = prof.graduation_year || '';
  document.getElementById('profSkills').value = (prof.skills || []).join(', ');
  document.getElementById('prefMinScore').value = prefs.min_matching_score ?? 70;
  document.getElementById('prefLocations').value = (prefs.preferred_locations || []).join(', ');
  document.getElementById('prefRemote').value = prefs.remote_preference || 'include_remote';
  document.getElementById('prefFreshness').value = String(prefs.default_freshness_hours ?? 24);
  document.getElementById('prefExclCompanies').value = (prefs.excluded_companies || []).join(', ');
  document.getElementById('prefExclKeywords').value = (prefs.excluded_keywords || []).join(', ');
}

async function saveProfileForm(e) {
  e.preventDefault();
  await Promise.all([
    fetch('/api/profile', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: document.getElementById('profName').value,
        email: document.getElementById('profEmail').value,
        experience_years: parseFloat(document.getElementById('profExpYears').value) || 0.5,
        experience_label: document.getElementById('profExpLabel').value,
        graduation_year: document.getElementById('profGradYear').value || null,
        skills: document.getElementById('profSkills').value,
      }),
    }),
    fetch('/api/preferences', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        min_matching_score: parseInt(document.getElementById('prefMinScore').value, 10) || 70,
        preferred_locations: document.getElementById('prefLocations').value,
        remote_preference: document.getElementById('prefRemote').value,
        default_freshness_hours: parseInt(document.getElementById('prefFreshness').value, 10) || 24,
        excluded_companies: document.getElementById('prefExclCompanies').value,
        excluded_keywords: document.getElementById('prefExclKeywords').value,
      }),
    }),
  ]);
  alert('Profile and preferences saved.');
}

async function uploadAndParseResume() {
  const input = document.getElementById('resumeFileInput');
  if (!input.files || !input.files[0]) {
    alert('Choose a PDF or DOCX resume first.');
    return;
  }
  const fd = new FormData();
  fd.append('file', input.files[0]);
  const res = await fetch('/api/resume/parse', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok) {
    alert(data.error || 'Resume parse failed');
    return;
  }
  parsedResumePreview = data;
  document.getElementById('resumeReviewBox').classList.remove('hidden');
  document.getElementById('resumeExtractedSkills').value = (data.skills || []).join(', ');
  document.getElementById('resumeExtractedExp').value = (data.experience || []).join('\n');
  document.getElementById('resumeExtractedProjects').value = (data.projects || []).join('\n');
  document.getElementById('resumeExtractedEdu').value = [...(data.education || []), ...(data.certifications || [])].join('\n');
}

async function applyParsedResume() {
  if (!parsedResumePreview) return;
  const skills = document.getElementById('resumeExtractedSkills').value.split(',').map(s => s.trim()).filter(Boolean);
  parsedResumePreview.skills = skills;
  parsedResumePreview.experience = document.getElementById('resumeExtractedExp').value.split('\n').filter(Boolean);
  parsedResumePreview.projects = document.getElementById('resumeExtractedProjects').value.split('\n').filter(Boolean);

  await fetch('/api/resume/apply', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(parsedResumePreview),
  });
  await loadProfileAndPrefs();
  alert('Reviewed resume details saved to your profile.');
}

async function loadPlatformHealth() {
  const res = await fetch('/api/platform-health');
  const data = await res.json();
  document.getElementById('healthCardsGrid').innerHTML = ['linkedin', 'naukri', 'indeed'].map(plat => {
    const h = data[plat] || {};
    const rate = h.success_rate !== null && h.success_rate !== undefined ? `${h.success_rate}%` : 'No runs yet';
    return `
      <div class="panel p-5 space-y-2 text-xs">
        <div class="flex justify-between items-center">
          <h2 class="font-bold text-base capitalize">${plat}</h2>
          <span class="badge bg-[#faf8f5] border border-[#dcd6ce]">Success: ${rate}</span>
        </div>
        <div class="grid grid-cols-2 gap-1 pt-2 border-t border-[#ece7e0]">
          <span>Stored Jobs:</span><strong>${h.stored_jobs_count || 0}</strong>
          <span>Avg Duration:</span><strong>${h.avg_duration_seconds || 0}s</strong>
          <span>Parsing Failures:</span><strong>${h.parsing_failures || 0}</strong>
          <span>Rate Limits:</span><strong>${h.rate_limits || 0}</strong>
          <span>Network Failures:</span><strong>${h.network_failures || 0}</strong>
          <span>Auth Challenges:</span><strong>${h.auth_requirements || 0}</strong>
          <span>Missing Desc (DB):</span><strong>${h.stored_missing_rates?.description_pct || 0}%</strong>
          <span>Missing Date (DB):</span><strong>${h.stored_missing_rates?.date_posted_pct || 0}%</strong>
        </div>
        <div class="pt-2 text-[11px] text-[#5c5752]">
          <div>Last Success: ${esc(h.last_success_at || 'Never')}</div>
          <div>Last Failure: ${esc(h.last_failure_at || 'None')}</div>
        </div>
      </div>
    `;
  }).join('');
}

async function loadEvaluationReports() {
  const res = await fetch('/api/evaluation/reports');
  const reports = await res.json();
  const container = document.getElementById('evaluationContainer');
  if (!reports || reports.length === 0) {
    container.innerHTML = '<div class="panel p-8 text-center text-xs text-[#5c5752]">No evaluation runs recorded yet. Click "Run Benchmark Evaluation" above to measure accuracy against the labelled dataset.</div>';
    return;
  }
  const latest = reports[0].metrics;
  const ov = latest.overall;
  container.innerHTML = `
    <div class="panel p-5 space-y-3">
      <div class="flex flex-wrap justify-between items-center gap-2">
        <h2 class="font-bold text-sm">${esc(latest.benchmark_name)}</h2>
        <span class="text-xs text-[#5c5752]">Samples: ${latest.sample_size} • Type: ${esc(latest.benchmark_type)}</span>
      </div>
      <p class="text-xs text-[#92400e]">${esc(latest.limitations)}</p>
      <div class="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs pt-2">
        <div class="panel p-3 bg-[#faf8f5]"><div>Title Acc</div><strong class="text-lg">${ov.title_accuracy_pct}%</strong></div>
        <div class="panel p-3 bg-[#faf8f5]"><div>Company Acc</div><strong class="text-lg">${ov.company_accuracy_pct}%</strong></div>
        <div class="panel p-3 bg-[#faf8f5]"><div>Eligibility Acc</div><strong class="text-lg">${ov.eligibility_classification_accuracy_pct}%</strong></div>
        <div class="panel p-3 bg-[#faf8f5]"><div>Precision / Recall</div><strong class="text-lg">${ov.relevance_precision_pct}% / ${ov.relevance_recall_pct}%</strong></div>
        <div class="panel p-3 bg-[#faf8f5]"><div>Dup Prec / Rec</div><strong class="text-lg">${ov.duplicate_precision_pct}% / ${ov.duplicate_recall_pct}%</strong></div>
      </div>
    </div>
  `;
}

async function runBenchmarkEvaluation() {
  const btn = document.getElementById('btnRunEval');
  btn.disabled = true;
  btn.textContent = 'Running...';
  try {
    await fetch('/api/evaluation/run', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    await loadEvaluationReports();
  } finally {
    btn.disabled = false;
    btn.textContent = 'Run Benchmark Evaluation';
  }
}

async function loadSettingsView() {
  const [pRes, cRes] = await Promise.all([fetch('/api/preferences'), fetch('/api/categories')]);
  const prefs = await pRes.json();
  categoriesMap = await cRes.json();
  const w = prefs.scoring_weights || {};
  document.getElementById('wTitle').value = w.title_relevance ?? 25;
  document.getElementById('wExp').value = w.experience_compatibility ?? 25;
  document.getElementById('wSkills').value = w.technical_skills ?? 25;
  document.getElementById('wLoc').value = w.location_compatibility ?? 10;
  document.getElementById('wDesc').value = w.description_relevance ?? 10;
  document.getElementById('wFresh').value = w.freshness ?? 5;

  const sc = prefs.schedule_config || {};
  document.getElementById('schedEnabled').checked = Boolean(sc.enabled);
  document.getElementById('schedTime').value = sc.run_time || '09:00';
  document.getElementById('schedEmail').value = sc.recipient_email || '';
  document.getElementById('schedEmailEnabled').checked = Boolean(sc.email_enabled);
  document.getElementById('schedSmtpHost').value = sc.smtp_host || '';
  document.getElementById('schedSmtpUser').value = sc.smtp_user || '';

  document.getElementById('settingsCategoriesEditor').innerHTML = Object.values(categoriesMap).map(c => `
    <div class="border border-[#dcd6ce] rounded-lg p-3 bg-[#faf8f5]">
      <div class="font-bold text-xs mb-1">${esc(c.label)} <span class="text-[#5c5752]">(${esc(c.track)})</span></div>
      <textarea data-cat-key="${esc(c.key)}" rows="2" class="cat-roles-input input-field text-xs">${esc(c.roles.join(', '))}</textarea>
    </div>
  `).join('');
}

async function saveSettingsForm(e) {
  e.preventDefault();
  const weights = {
    title_relevance: parseInt(document.getElementById('wTitle').value, 10) || 25,
    experience_compatibility: parseInt(document.getElementById('wExp').value, 10) || 25,
    technical_skills: parseInt(document.getElementById('wSkills').value, 10) || 25,
    location_compatibility: parseInt(document.getElementById('wLoc').value, 10) || 10,
    description_relevance: parseInt(document.getElementById('wDesc').value, 10) || 10,
    freshness: parseInt(document.getElementById('wFresh').value, 10) || 5,
  };
  const schedule_config = {
    enabled: document.getElementById('schedEnabled').checked,
    frequency: 'daily',
    run_time: document.getElementById('schedTime').value || '09:00',
    email_enabled: document.getElementById('schedEmailEnabled').checked,
    smtp_host: document.getElementById('schedSmtpHost').value,
    smtp_port: 587,
    smtp_user: document.getElementById('schedSmtpUser').value,
    recipient_email: document.getElementById('schedEmail').value,
  };
  await fetch('/api/preferences', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ scoring_weights: weights, schedule_config }),
  });
  alert('Settings saved.');
}

async function saveCategoriesEditor() {
  const payload = {};
  document.querySelectorAll('.cat-roles-input').forEach(el => {
    const key = el.dataset.catKey;
    const cat = categoriesMap[key];
    if (!cat) return;
    payload[key] = {
      label: cat.label,
      track: cat.track,
      roles: el.value.split(',').map(r => r.trim()).filter(Boolean),
    };
  });
  const res = await fetch('/api/categories', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  categoriesMap = await res.json();
  populateCategorySelect();
  alert('Categories updated.');
}

async function triggerScheduledNow() {
  const res = await fetch('/api/scheduler/trigger', { method: 'POST' });
  const data = await res.json();
  if (!res.ok) {
    alert(data.error || 'Could not start scheduled run');
    return;
  }
  trackRun(data.id);
}

async function resetDatabase(mode) {
  const msg = mode === 'full'
    ? 'Delete the entire database (jobs, applications, search history, and profile/preferences) and recreate a fresh empty database? A backup will be saved in output/backups/.'
    : 'Clear all discovered jobs, search history, and application records while keeping your profile and preferences? A backup will be saved in output/backups/.';
  if (!confirm(msg)) return;

  const statusEl = document.getElementById('dbResetStatus');
  const res = await fetch('/api/database/reset', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode, confirm: true }),
  });
  const data = await res.json();
  if (!res.ok) {
    alert(data.error || 'Database reset failed');
    return;
  }

  statusEl.classList.remove('hidden');
  statusEl.textContent = `Database reset (${data.mode}). Remaining jobs: ${data.remaining_jobs}.` +
    (data.backup_path ? ` Backup saved: ${data.backup_path}` : '');

  await Promise.all([loadDashboardSummary(), loadJobs(1)]);
  if (mode === 'full') {
    await loadProfileAndPrefs();
  }
}

initApp();
