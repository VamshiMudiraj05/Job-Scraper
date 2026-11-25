"""
Job Scraper India - Lightweight Local Web Dashboard
Run with: npm run dev (or python app.py)
Access at: http://127.0.0.1:5000
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any
from flask import Flask, jsonify, render_template_string, request, send_from_directory
import pandas as pd

from jobspy import scrape_jobs
from jobspy.model import Country
from jobspy.storage import JobDatabase, normalize_text

app = Flask(__name__)
DB_PATH = Path("output/jobs.db")
db = JobDatabase(DB_PATH)

# ==============================================================================
# TARGET CATEGORIES & ROLES
# ==============================================================================

DEVELOPMENT_ROLES = [
    "Software Engineer",
    "Associate Software Engineer",
    "Software Developer",
    "Associate Software Developer",
    "Junior Software Engineer",
    "Graduate Software Engineer",
    "Entry-Level Software Engineer",
    "Full Stack Developer",
    "Python Full Stack Developer",
    "Java Full Stack Developer",
    "Front-End Developer",
    "Back-End Developer",
    "Java Developer",
    "Python Developer",
    "Backend Engineer",
    "Frontend Engineer",
    "Web Developer",
    "Application Developer",
    "Software Development Engineer",
    "SDE I",
    "Application Engineer",
    "Software Engineer Intern",
    "Full Stack Developer Intern",
    "Front-End Developer Intern",
    "Back-End Developer Intern",
    "Java Developer Intern",
    "Python Developer Intern",
]

DATA_ROLES = [
    "Data Scientist",
    "Associate Data Scientist",
    "Junior Data Scientist",
    "Data Analyst",
    "Associate Data Analyst",
    "Junior Data Analyst",
    "Business Data Analyst",
    "Data Engineer",
    "Associate Data Engineer",
    "Junior Data Engineer",
    "Big Data Engineer",
    "Analytics Engineer",
    "Machine Learning Engineer",
    "AI/ML Engineer",
    "Junior Machine Learning Engineer",
    "Data Science Intern",
    "Data Analyst Intern",
    "Data Engineer Intern",
    "Machine Learning Intern",
    "AI Engineer",
    "Associate AI Engineer",
    "Junior AI Engineer",
    "Generative AI Engineer",
    "AI Application Developer",
    "AI Software Engineer",
    "Applied AI Engineer",
    "LLM Engineer",
    "AI Agent Engineer",
    "NLP Engineer",
    "Deep Learning Engineer",
    "MLOps Engineer",
    "AML Engineer",
    "Associate AML Engineer",
    "Junior AML Engineer",
]


def classify_track(title: str | None) -> str:
    norm = normalize_text(title)
    data_keywords = [
        "data", "scientist", "analyst", "analytics", "machine learning",
        "ai engineer", "ai software", "applied ai", "ml engineer", "ai/ml",
        "deep learning", "nlp", "llm", "generative ai", "mlops", "aml",
    ]
    if any(k in norm for k in data_keywords):
        return "data"
    return "development"


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Job Scraper India • Boutique Job Discovery Engine</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
  <style>
    @font-face {
      font-family: 'MDNichrome';
      src: url('/assets/asset-004.woff') format('woff');
      font-weight: 700;
      font-style: normal;
      font-display: swap;
    }
    @font-face {
      font-family: 'MDNichrome';
      src: url('/assets/asset-005.woff') format('woff');
      font-weight: 400;
      font-style: normal;
      font-display: swap;
    }
    @font-face {
      font-family: 'NeueMontreal';
      src: url('/assets/asset-006.otf') format('opentype');
      font-weight: 500;
      font-style: normal;
      font-display: swap;
    }
    @font-face {
      font-family: 'NeueMontreal';
      src: url('/assets/asset-007.otf') format('opentype');
      font-weight: 400;
      font-style: normal;
      font-display: swap;
    }

    :root {
      --brand-primary: #FF5400;
      --brand-secondary: #F8EEE8;
      --brand-accent: #F9E2E1;
      --brand-white: #FDF8F5;
      --brand-black: #111111;
      --font-display: 'MDNichrome', 'Syne', 'Clash Display', 'Cabinet Grotesk', -apple-system, sans-serif;
      --font-body: 'NeueMontreal', 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }

    body {
      background-color: var(--brand-secondary);
      color: var(--brand-black);
      font-family: var(--font-body);
      -webkit-font-smoothing: antialiased;
    }

    .font-display {
      font-family: var(--font-display);
    }

    /* Studio Card Tokens */
    .studio-card {
      background-color: var(--brand-white);
      border: 1.5px solid var(--brand-black);
      border-radius: 18px;
      box-shadow: 4px 4px 0px var(--brand-black);
      transition: all 0.25s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .studio-card:hover {
      box-shadow: 6px 6px 0px var(--brand-primary);
    }

    .job-card {
      background-color: #FFFFFF;
      border: 1.5px solid var(--brand-black);
      border-radius: 16px;
      box-shadow: 3px 3px 0px var(--brand-black);
      transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .job-card:hover {
      transform: translate(-2px, -2px);
      box-shadow: 5px 5px 0px var(--brand-primary);
      border-color: var(--brand-black);
    }

    /* Buttons */
    .btn-orange {
      background-color: var(--brand-primary);
      color: #FFFFFF;
      border: 1.5px solid var(--brand-black);
      border-radius: 9999px;
      box-shadow: 3px 3px 0px var(--brand-black);
      font-weight: 700;
      transition: all 0.2s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .btn-orange:hover:not(:disabled) {
      transform: translate(-1px, -1px);
      box-shadow: 4px 4px 0px var(--brand-black);
      background-color: #e04a00;
    }
    .btn-orange:active:not(:disabled) {
      transform: translate(1px, 1px);
      box-shadow: 2px 2px 0px var(--brand-black);
    }
    .btn-orange:disabled {
      opacity: 0.6;
      cursor: not-allowed;
    }

    .btn-pill {
      background-color: #FFFFFF;
      color: var(--brand-black);
      border: 1.5px solid var(--brand-black);
      border-radius: 9999px;
      box-shadow: 2px 2px 0px var(--brand-black);
      transition: all 0.2s ease;
    }
    .btn-pill:hover {
      background-color: var(--brand-accent);
      transform: translate(-1px, -1px);
      box-shadow: 3px 3px 0px var(--brand-black);
    }

    /* Floating Pill Badges */
    .slanted-pill {
      display: inline-flex;
      align-items: center;
      padding: 0.35rem 0.85rem;
      border-radius: 9999px;
      font-size: 0.75rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      border: 1.5px solid var(--brand-black);
      box-shadow: 2px 2px 0px var(--brand-black);
    }

    /* Track Segmented Switch */
    .track-btn {
      padding: 0.6rem 1.25rem;
      border-radius: 9999px;
      font-weight: 700;
      font-size: 0.85rem;
      border: 1.5px solid transparent;
      transition: all 0.2s ease;
      cursor: pointer;
    }
    .track-btn.active {
      background-color: var(--brand-primary);
      color: #FFFFFF;
      border-color: var(--brand-black);
      box-shadow: 2px 2px 0px var(--brand-black);
    }
    .track-btn:not(.active) {
      background-color: #FFFFFF;
      color: var(--brand-black);
      border-color: #E2D4CA;
    }
    .track-btn:not(.active):hover {
      background-color: var(--brand-accent);
      border-color: var(--brand-black);
    }


    /* Portal Badges */
    .badge-linkedin {
      background-color: #0A66C2;
      color: #FFFFFF;
    }
    .badge-naukri {
      background-color: #111111;
      color: #FFFFFF;
    }
    .badge-indeed {
      background-color: #2164F3;
      color: #FFFFFF;
    }

    /* Select Inputs */
    .studio-select {
      background-color: #FFFFFF;
      border: 1.5px solid var(--brand-black);
      border-radius: 10px;
      padding: 0.5rem 0.85rem;
      font-size: 0.85rem;
      font-weight: 600;
      color: var(--brand-black);
      box-shadow: 2px 2px 0px var(--brand-black);
      cursor: pointer;
      outline: none;
      transition: all 0.15s ease;
    }
    .studio-select:focus {
      border-color: var(--brand-primary);
      box-shadow: 2px 2px 0px var(--brand-primary);
    }
  </style>
</head>
<body class="min-h-screen flex flex-col justify-between selection:bg-[#FF5400] selection:text-white">

  <!-- Micro Announcement Bar -->
  <div class="bg-[#111111] text-[#F8EEE8] text-xs py-1.5 px-4 font-medium tracking-wide flex justify-between items-center border-b border-[#222]">
    <div class="flex items-center gap-2">
      <span class="inline-block w-2 h-2 rounded-full bg-[#FF5400] animate-pulse"></span>
      <span>HYDERABAD & INDIA • LINKEDIN DISCOVERY ENGINE</span>
    </div>
    <div class="hidden sm:flex items-center gap-4 text-[11px] text-[#C4B7AF]">
      <span>FAST GUEST SEARCH</span>
      <span>•</span>
      <span>STRICT RELEVANCE SCORING</span>
      <span>•</span>
      <span>0-2 YRS CAREERS</span>
    </div>
  </div>

  <!-- Main Studio Header -->
  <header class="bg-[#F8EEE8] border-b-2 border-[#111111] sticky top-0 z-40">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
      <div class="flex justify-between items-center h-20">
        <!-- Logo -->
        <a href="/" class="flex items-center gap-3 group">
          <div class="w-11 h-11 rounded-xl bg-[#FF5400] text-white flex items-center justify-center font-display font-bold text-2xl border-2 border-[#111111] shadow-[2px_2px_0px_#111111] group-hover:rotate-6 transition">
            JS
          </div>
          <div>
            <div class="flex items-center gap-2">
              <span class="font-display font-bold text-2xl tracking-tight text-[#111111]">JOB SCRAPER</span>
              <span class="bg-[#FF5400] text-white font-bold text-[10px] tracking-widest px-1.5 py-0.5 rounded border border-[#111111]">INDIA</span>
            </div>
            <p class="text-[11px] font-semibold text-[#665D57] -mt-1 tracking-wider uppercase">Boutique Job Discovery Studio</p>
          </div>
        </a>

        <!-- Quick Actions -->
        <div class="flex items-center gap-3">
          <a href="/api/export-csv" class="btn-pill px-3.5 py-2 text-xs font-bold flex items-center gap-1.5 hidden sm:inline-flex" title="Export database to CSV">
            <i class="fa-solid fa-download"></i>
            <span>Export CSV</span>
          </a>
          <button onclick="openSearchModal()" class="btn-orange px-4 py-2 text-xs font-bold flex items-center gap-1.5">
            <i class="fa-solid fa-magnifying-glass"></i>
            <span>Custom Search</span>
            <span class="text-sm">↗</span>
          </button>
        </div>
      </div>
    </div>
  </header>

  <!-- Editorial Hero Section -->
  <section class="relative pt-10 pb-8 px-4 sm:px-6 lg:px-8 border-b-2 border-[#111111] bg-[#F8EEE8] overflow-hidden">
    <div class="max-w-7xl mx-auto text-center relative z-10">
      
      <!-- Slanted Floating Badges -->
      <div class="flex flex-wrap justify-center items-center gap-3 mb-4">
        <div class="slanted-pill bg-[#F9E2E1] text-[#FF5400] -rotate-3">
          <i class="fa-brands fa-linkedin mr-1.5 text-sm"></i> LinkedIn First Engine
        </div>
        <div class="slanted-pill bg-[#FFFFFF] text-[#111111] rotate-2">
          <i class="fa-solid fa-location-dot mr-1.5 text-xs text-[#FF5400]"></i> Hyderabad & India Remote
        </div>
        <div class="slanted-pill bg-[#111111] text-[#F8EEE8] -rotate-1">
          <i class="fa-solid fa-bolt mr-1.5 text-xs text-amber-400"></i> Entry-Level & 0–2 Yrs
        </div>
      </div>

      <!-- Main Headline in Display Font -->
      <h1 class="font-display font-extrabold text-4xl sm:text-6xl tracking-tight text-[#111111] max-w-4xl mx-auto uppercase leading-[1.08]">
        DISCOVER YOUR NEXT <span class="text-[#FF5400] underline decoration-[#111111] decoration-wavy decoration-2">DEV & DATA</span> CAREER
      </h1>
      
      <p class="mt-4 text-base sm:text-lg text-[#554D47] max-w-2xl mx-auto font-medium leading-relaxed">
        Curated software engineering, data science, and AI opportunities discovered directly across India with strict 0–100 relevance scoring and zero noise.
      </p>
    </div>
  </section>

  <!-- Main Content Layout -->
  <main class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 w-full flex-grow">

    <!-- Active Track Search Deck (Studio Card) -->
    <div class="studio-card p-6 sm:p-8 mb-8 relative bg-[#FDF8F5]">
      <div class="flex flex-col md:flex-row md:items-center justify-between gap-6">
        <div class="max-w-2xl">
          <div class="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#FF5400] mb-1">
            <i class="fa-solid fa-crosshairs"></i>
            <span id="deckCategoryPill">CURRENT FOCUS: SOFTWARE DEVELOPMENT</span>
          </div>
          <h2 id="deckTitle" class="font-display font-bold text-2xl sm:text-3xl text-[#111111]">
            Software Development Track (27 Target Roles)
          </h2>
          <p id="deckDescription" class="text-sm text-[#665D57] mt-2 font-medium">
            Software Engineer, Associate Software Engineer, Full Stack, Java/Python Developer, Backend, Frontend, SDE I, and Developer Internships.
          </p>

          <!-- Active Filter Chips for Track Search -->
          <div class="flex flex-wrap gap-2 mt-4 pt-4 border-t border-[#E8DCD4] text-xs font-semibold text-[#554D47]">
            <span class="text-[11px] uppercase tracking-wider text-[#998A80] self-center">Search Active Rules:</span>
            <span id="badgeFilterSite" class="bg-[#FFFFFF] border border-[#111111] px-2.5 py-1 rounded-full shadow-[1px_1px_0px_#111111]">
              <i class="fa-brands fa-linkedin text-[#0A66C2]"></i> LinkedIn Only
            </span>
            <span id="badgeFilterDate" class="bg-[#FFFFFF] border border-[#111111] px-2.5 py-1 rounded-full shadow-[1px_1px_0px_#111111]">
              <i class="fa-regular fa-clock"></i> All Time
            </span>
            <span id="badgeFilterSeniority" class="bg-[#FFFFFF] border border-[#111111] px-2.5 py-1 rounded-full shadow-[1px_1px_0px_#111111]">
              <i class="fa-solid fa-graduation-cap text-[#FF5400]"></i> Entry-Level (0-2 Yrs)
            </span>
            <span id="badgeFilterLoc" class="bg-[#FFFFFF] border border-[#111111] px-2.5 py-1 rounded-full shadow-[1px_1px_0px_#111111]">
              <i class="fa-solid fa-location-dot"></i> Hyderabad
            </span>
            <span id="badgeFilterScore" class="bg-[#FFFFFF] border border-[#111111] px-2.5 py-1 rounded-full shadow-[1px_1px_0px_#111111]">
              <i class="fa-solid fa-bolt text-amber-500"></i> Score >= 70
            </span>
          </div>
        </div>

        <!-- Big Trigger Button & Track Focus -->
        <div class="flex-shrink-0 flex flex-col sm:items-end gap-3.5">
          <!-- Track Focus Segmented Controls -->
          <div class="flex items-center bg-[#EDE3DC] p-1.5 rounded-full border border-[#D5C6BB] shadow-[2px_2px_0px_#111111]">
            <button onclick="selectTrack('development')" id="tabBtnDev" class="track-btn active flex items-center gap-1.5">
              <i class="fa-solid fa-code text-xs"></i>
              <span>Development (<span id="countDev">0</span>)</span>
            </button>
            <button onclick="selectTrack('data')" id="tabBtnData" class="track-btn flex items-center gap-1.5">
              <i class="fa-solid fa-brain text-xs"></i>
              <span>Data & AI (<span id="countData">0</span>)</span>
            </button>
            <button onclick="selectTrack('all')" id="tabBtnAll" class="track-btn flex items-center gap-1.5">
              <i class="fa-solid fa-layer-group text-xs"></i>
              <span>All (<span id="countAll">0</span>)</span>
            </button>
          </div>

          <!-- Big Trigger Button -->
          <button id="btnSearchTrack" onclick="triggerCurrentTrackSearch()" class="btn-orange px-6 py-4 text-sm sm:text-base font-bold flex items-center gap-3 w-full sm:w-auto justify-center">
            <i class="fa-solid fa-bolt text-amber-300"></i>
            <span id="btnSearchTrackLabel">Search 27 Roles on LinkedIn</span>
            <span class="text-lg">↗</span>
          </button>
        </div>
      </div>
    </div>

    <!-- Metrics Stat Blocks -->
    <div class="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
      <div class="studio-card p-5 bg-[#FFFFFF]">
        <div class="flex items-center justify-between">
          <div>
            <p class="text-[11px] font-bold text-[#887C74] uppercase tracking-wider">Total Discovered</p>
            <h3 id="statTotal" class="font-display font-black text-3xl sm:text-4xl text-[#111111] mt-1">0</h3>
          </div>
          <div class="w-10 h-10 rounded-xl bg-[#F9E2E1] text-[#FF5400] flex items-center justify-center text-lg border border-[#111111]">
            <i class="fa-solid fa-briefcase"></i>
          </div>
        </div>
      </div>

      <div class="studio-card p-5 bg-[#FFFFFF]">
        <div class="flex items-center justify-between">
          <div>
            <p class="text-[11px] font-bold text-[#887C74] uppercase tracking-wider">LinkedIn Jobs</p>
            <h3 id="statLinkedIn" class="font-display font-black text-3xl sm:text-4xl text-[#0A66C2] mt-1">0</h3>
          </div>
          <div class="w-10 h-10 rounded-xl bg-[#0A66C2] text-white flex items-center justify-center text-lg border border-[#111111]">
            <i class="fa-brands fa-linkedin-in"></i>
          </div>
        </div>
      </div>

      <div class="studio-card p-5 bg-[#FFFFFF]">
        <div class="flex items-center justify-between">
          <div>
            <p class="text-[11px] font-bold text-[#887C74] uppercase tracking-wider">Naukri & Indeed</p>
            <h3 id="statSecondary" class="font-display font-black text-3xl sm:text-4xl text-[#111111] mt-1">0</h3>
          </div>
          <div class="w-10 h-10 rounded-xl bg-[#EFE8E2] text-[#111111] flex items-center justify-center text-lg border border-[#111111]">
            <i class="fa-solid fa-layer-group"></i>
          </div>
        </div>
      </div>

      <div class="studio-card p-5 bg-[#FFFFFF]">
        <div class="flex items-center justify-between">
          <div>
            <p class="text-[11px] font-bold text-[#887C74] uppercase tracking-wider">Fresher / 0–2 Yrs</p>
            <h3 id="statFresher" class="font-display font-black text-3xl sm:text-4xl text-emerald-600 mt-1">0</h3>
          </div>
          <div class="w-10 h-10 rounded-xl bg-emerald-100 text-emerald-800 flex items-center justify-center text-lg border border-[#111111]">
            <i class="fa-solid fa-graduation-cap"></i>
          </div>
        </div>
      </div>
    </div>

    <!-- Filter & Search Toolbar (Studio Card) -->
    <div class="studio-card p-5 mb-8 bg-[#FDF8F5]">
      <div class="flex flex-col lg:flex-row gap-4 items-center justify-between">
        <!-- Search Input -->
        <div class="w-full lg:flex-1 relative">
          <i class="fa-solid fa-magnifying-glass absolute left-4 top-3.5 text-[#887C74]"></i>
          <input type="text" id="searchInput" oninput="onFilterChanged()" placeholder="Filter by title, company, skills, or stack..." 
                 class="w-full pl-11 pr-4 py-2.5 bg-white border-[1.5px] border-[#111111] rounded-full text-sm font-medium focus:outline-none focus:ring-2 focus:ring-[#FF5400] shadow-[2px_2px_0px_#111111]">
        </div>

        <!-- Filter Selects -->
        <div class="flex flex-wrap gap-2.5 items-center w-full lg:w-auto">
          <select id="scoreFilter" onchange="onFilterChanged()" class="studio-select" title="Minimum Relevance Score">
            <option value="70">Score: >= 70 (Approved)</option>
            <option value="80">Score: >= 80 (High Match)</option>
            <option value="90">Score: >= 90 (Top Tier)</option>
            <option value="0">All Scores</option>
          </select>

          <select id="siteFilter" onchange="onFilterChanged()" class="studio-select" title="Target Job Portal">
            <option value="linkedin" selected>LinkedIn Only</option>
            <option value="all">All Sources</option>
            <option value="naukri">Naukri Only</option>
            <option value="indeed">Indeed Only</option>
          </select>

          <select id="dateFilter" onchange="onFilterChanged()" class="studio-select" title="Posting Time Window">
            <option value="all" selected>All Time</option>
            <option value="24">Past 24 Hours</option>
            <option value="72">Past 3 Days</option>
            <option value="168">Past Week</option>
            <option value="720">Past Month</option>
          </select>

          <select id="fresherFilter" onchange="onFilterChanged()" class="studio-select" title="Seniority Preference">
            <option value="entry_level" selected>Entry-Level (0-2 Yrs)</option>
            <option value="fresher_only">Strict Freshers Only</option>
            <option value="all">All Seniority</option>
          </select>

          <select id="remoteFilter" onchange="onFilterChanged()" class="studio-select" title="Location Preference">
            <option value="all">All Locations</option>
            <option value="hyderabad">Hyderabad</option>
            <option value="bangalore">Bangalore</option>
            <option value="mumbai">Mumbai</option>
            <option value="pune">Pune</option>
            <option value="chennai">Chennai</option>
            <option value="remote">Remote Only</option>
          </select>

          <!-- Buttons -->
          <button onclick="resetFilters()" class="btn-pill px-3 py-2 text-sm font-bold" title="Reset Filters to Default">
            <i class="fa-solid fa-arrow-rotate-left"></i>
          </button>

          <button onclick="fetchJobs()" class="btn-pill px-3 py-2 text-sm font-bold" title="Refresh Database">
            <i class="fa-solid fa-rotate-right"></i>
          </button>
        </div>
      </div>
    </div>

    <!-- Active Scraping Progress Box -->
    <div id="searchProgressBox" class="studio-card p-5 mb-8 bg-[#F9E2E1] border-2 border-[#FF5400] hidden">
      <div class="flex items-center gap-4">
        <div class="w-8 h-8 rounded-full border-3 border-[#FF5400] border-t-transparent animate-spin flex-shrink-0"></div>
        <div>
          <h4 id="progressTitle" class="font-display font-bold text-base text-[#111111]">
            Searching Target Roles on LinkedIn, Naukri & Indeed...
          </h4>
          <p id="progressSubtitle" class="text-xs font-semibold text-[#665D57] mt-0.5">
            Evaluating 0–100 relevance score and deduplicating jobs into SQLite database. Please wait...
          </p>
        </div>
      </div>
    </div>

    <!-- Loading Indicator -->
    <div id="loadingIndicator" class="text-center py-16">
      <div class="inline-block w-10 h-10 border-4 border-[#FF5400] border-t-transparent rounded-full animate-spin mb-3"></div>
      <p class="font-bold text-sm text-[#776D66]">Loading verified listings from SQLite database...</p>
    </div>

    <!-- Job Cards Grid -->
    <div id="jobsList" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 hidden">
      <!-- Injected via JavaScript -->
    </div>

    <!-- Empty Notice -->
    <div id="emptyNotice" class="studio-card text-center py-16 px-4 bg-white hidden">
      <div class="w-16 h-16 rounded-2xl bg-[#F9E2E1] text-[#FF5400] flex items-center justify-center mx-auto text-2xl mb-4 border border-[#111111] shadow-[2px_2px_0px_#111111]">
        <i class="fa-regular fa-folder-open"></i>
      </div>
      <h4 class="font-display font-bold text-2xl text-[#111111]">No Job Listings Found</h4>
      <p class="text-sm font-medium text-[#776D66] mt-2 max-w-sm mx-auto">
        Try relaxing your filters above, or click <strong class="text-[#FF5400]">"Search Roles on LinkedIn"</strong> to discover fresh opportunities.
      </p>
    </div>
  </main>

  <!-- Custom Search Modal -->
  <div id="searchModal" class="fixed inset-0 bg-[#111111]/70 backdrop-blur-sm z-50 flex items-center justify-center p-4 hidden">
    <div class="bg-[#FDF8F5] rounded-2xl max-w-lg w-full p-6 sm:p-8 border-2 border-[#111111] shadow-[8px_8px_0px_#FF5400]">
      <div class="flex justify-between items-center mb-6">
        <div>
          <span class="text-[10px] font-bold uppercase tracking-wider text-[#FF5400]">CUSTOM SEARCH STUDIO</span>
          <h3 class="font-display font-bold text-2xl text-[#111111]">Discover Targeted Jobs</h3>
        </div>
        <button onclick="closeSearchModal()" class="w-8 h-8 rounded-full border border-[#111111] bg-white flex items-center justify-center text-[#111111] hover:bg-[#F9E2E1] transition">
          <i class="fa-solid fa-xmark"></i>
        </button>
      </div>

      <form id="searchForm" onsubmit="executeCustomSearch(event)" class="space-y-4">
        <div>
          <label class="block text-xs font-bold uppercase text-[#665D57] mb-1.5">Job Role / Search Query</label>
          <input type="text" id="modalKeyword" required placeholder="e.g. Full Stack Developer, AI Engineer, SDE I"
                 class="w-full px-4 py-2.5 bg-white border-[1.5px] border-[#111111] rounded-xl text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-[#FF5400]">
        </div>

        <div>
          <label class="block text-xs font-bold uppercase text-[#665D57] mb-1.5">Target Location</label>
          <input type="text" id="modalLocation" value="Hyderabad, Telangana, India" required
                 class="w-full px-4 py-2.5 bg-white border-[1.5px] border-[#111111] rounded-xl text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-[#FF5400]">
        </div>

        <div class="grid grid-cols-2 gap-4">
          <div>
            <label class="block text-xs font-bold uppercase text-[#665D57] mb-1.5">Results Wanted</label>
            <input type="number" id="modalResults" min="1" max="50" value="15"
                   class="w-full px-4 py-2.5 bg-white border-[1.5px] border-[#111111] rounded-xl text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-[#FF5400]">
          </div>
          <div>
            <label class="block text-xs font-bold uppercase text-[#665D57] mb-1.5">Posting Window</label>
            <select id="modalHours" class="w-full px-4 py-2.5 bg-white border-[1.5px] border-[#111111] rounded-xl text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-[#FF5400]">
              <option value="24">Past 24 hours</option>
              <option value="72" selected>Past 3 days</option>
              <option value="168">Past week</option>
              <option value="720">Past month</option>
            </select>
          </div>
        </div>

        <div>
          <label class="block text-xs font-bold uppercase text-[#665D57] mb-2">Sources to Search</label>
          <div class="flex gap-4">
            <label class="flex items-center gap-2 text-sm text-[#111111] font-semibold cursor-pointer">
              <input type="checkbox" id="srcLinkedIn" checked class="rounded text-[#FF5400] focus:ring-[#FF5400]">
              <span class="text-[#0A66C2]">LinkedIn</span>
            </label>
            <label class="flex items-center gap-2 text-sm text-[#111111] font-semibold cursor-pointer">
              <input type="checkbox" id="srcNaukri" checked class="rounded text-[#FF5400] focus:ring-[#FF5400]">
              <span>Naukri</span>
            </label>
            <label class="flex items-center gap-2 text-sm text-[#111111] font-semibold cursor-pointer">
              <input type="checkbox" id="srcIndeed" checked class="rounded text-[#FF5400] focus:ring-[#FF5400]">
              <span class="text-blue-600">Indeed</span>
            </label>
          </div>
        </div>

        <div class="pt-4 flex justify-end gap-3 border-t border-[#E8DCD4]">
          <button type="button" onclick="closeSearchModal()" class="btn-pill px-4 py-2.5 text-xs font-bold">Cancel</button>
          <button type="submit" id="searchSubmitBtn" class="btn-orange px-6 py-2.5 text-xs font-bold flex items-center gap-2">
            <span>Start Scraping</span>
            <span class="text-sm">↗</span>
          </button>
        </div>
      </form>
    </div>
  </div>

  <!-- Studio Footer -->
  <footer class="bg-[#111111] text-[#F8EEE8] border-t-2 border-[#111111] py-8 px-4 sm:px-6 lg:px-8 mt-12">
    <div class="max-w-7xl mx-auto flex flex-col sm:flex-row justify-between items-center gap-4 text-xs font-medium">
      <div class="flex items-center gap-3">
        <span class="font-display font-bold text-lg text-white">JOB SCRAPER INDIA</span>
        <span class="text-[#887C74]">|</span>
        <span class="text-[#887C74]">Hyderabad & India Local Job Discovery Tool</span>
      </div>
      <div class="text-[#887C74] flex items-center gap-2">
        <span>Fast Guest Search</span>
        <span>•</span>
        <span>Zero Cloud Dependencies</span>
        <span>•</span>
        <span>Local Scraping Engine</span>
      </div>
    </div>
  </footer>

  <!-- Dashboard JavaScript Logic -->
  <script>
    let allJobs = [];
    let activeTrack = 'development'; // 'development' | 'data' | 'all'

    function escapeHtml(str) {
      if (!str) return '';
      return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
    }

    function openSearchModal() {
      document.getElementById('searchModal').classList.remove('hidden');
    }

    function closeSearchModal() {
      document.getElementById('searchModal').classList.add('hidden');
    }

    function selectTrack(track) {
      activeTrack = track;

      // Update Header Tab styling
      const btnDev = document.getElementById('tabBtnDev');
      const btnData = document.getElementById('tabBtnData');
      const btnAll = document.getElementById('tabBtnAll');

      if (btnDev) btnDev.className = track === 'development' ? 'track-btn active flex items-center gap-1.5' : 'track-btn flex items-center gap-1.5';
      if (btnData) btnData.className = track === 'data' ? 'track-btn active flex items-center gap-1.5' : 'track-btn flex items-center gap-1.5';
      if (btnAll) btnAll.className = track === 'all' ? 'track-btn active flex items-center gap-1.5' : 'track-btn flex items-center gap-1.5';

      // Update Track Deck texts
      const pill = document.getElementById('deckCategoryPill');
      const title = document.getElementById('deckTitle');
      const desc = document.getElementById('deckDescription');

      if (track === 'development') {
        if (pill) pill.innerText = 'CURRENT FOCUS: SOFTWARE DEVELOPMENT';
        if (title) title.innerText = 'Software Development Track (27 Target Roles)';
        if (desc) desc.innerText = 'Software Engineer, Associate Software Engineer, Full Stack, Java/Python Developer, Backend, Frontend, SDE I, and Developer Internships.';
      } else if (track === 'data') {
        if (pill) pill.innerText = 'CURRENT FOCUS: DATA SCIENCE & AI';
        if (title) title.innerText = 'Data Science & AI Track (34 Target Roles)';
        if (desc) desc.innerText = 'Data Scientist, Data Analyst, Data Engineer, Machine Learning, AI/ML Engineer, LLM Engineer, MLOps, and AI Internships.';
      } else {
        if (pill) pill.innerText = 'CURRENT FOCUS: ALL TARGET ROLES';
        if (title) title.innerText = 'Combined Engineering & Data Track (61 Target Roles)';
        if (desc) desc.innerText = 'Searching across all defined Software Development, Data Science, and AI Engineering roles.';
      }

      updateActiveFilterBadges();
      applyFilters();
    }

    function onFilterChanged() {
      updateActiveFilterBadges();
      applyFilters();
    }

    function resetFilters() {
      document.getElementById('searchInput').value = '';
      document.getElementById('scoreFilter').value = '70';
      document.getElementById('siteFilter').value = 'linkedin';
      document.getElementById('dateFilter').value = 'all';
      document.getElementById('fresherFilter').value = 'entry_level';
      document.getElementById('remoteFilter').value = 'all';
      onFilterChanged();
    }

    function updateActiveFilterBadges() {
      const site = document.getElementById('siteFilter').value;
      const dateVal = document.getElementById('dateFilter').value;
      const remote = document.getElementById('remoteFilter').value;
      const fresher = document.getElementById('fresherFilter').value;
      const score = document.getElementById('scoreFilter').value;

      // Site badge & button label
      let siteHtml = '<i class="fa-solid fa-globe"></i> All Sources';
      let siteBtnRoleCount = activeTrack === 'development' ? '27 Roles' : (activeTrack === 'data' ? '34 Roles' : '61 Roles');
      let siteBtnLabel = `Search ${siteBtnRoleCount} on LinkedIn`;

      if (site === 'linkedin') {
        siteHtml = '<i class="fa-brands fa-linkedin text-[#0A66C2]"></i> <span class="font-bold">LinkedIn Only</span>';
        siteBtnLabel = `Search ${siteBtnRoleCount} on LinkedIn`;
      } else if (site === 'naukri') {
        siteHtml = '<span class="font-bold">Naukri Only</span>';
        siteBtnLabel = `Search ${siteBtnRoleCount} on Naukri`;
      } else if (site === 'indeed') {
        siteHtml = '<span class="text-blue-600 font-bold">Indeed Only</span>';
        siteBtnLabel = `Search ${siteBtnRoleCount} on Indeed`;
      } else {
        siteBtnLabel = `Search ${siteBtnRoleCount} on All Sources`;
      }

      // Date badge
      let dateHtml = '<i class="fa-regular fa-clock"></i> All Time';
      if (dateVal === '24') dateHtml = '<i class="fa-regular fa-clock text-[#FF5400]"></i> <span class="font-bold text-[#FF5400]">Past 24 Hours</span>';
      else if (dateVal === '72') dateHtml = '<i class="fa-regular fa-clock text-[#FF5400]"></i> <span class="font-bold">Past 3 Days</span>';
      else if (dateVal === '168') dateHtml = '<i class="fa-regular fa-clock"></i> <span class="font-bold">Past Week</span>';
      else if (dateVal === '720') dateHtml = '<i class="fa-regular fa-clock"></i> <span class="font-bold">Past Month</span>';

      // Location badge
      let locHtml = '<i class="fa-solid fa-location-dot"></i> All Locations';
      if (remote === 'remote') locHtml = '<i class="fa-solid fa-house-laptop text-violet-700"></i> <span class="font-bold">Remote (India)</span>';
      else if (remote === 'hyderabad') locHtml = '<i class="fa-solid fa-location-dot text-[#FF5400]"></i> <span class="font-bold">Hyderabad</span>';
      else if (remote === 'bangalore') locHtml = '<i class="fa-solid fa-location-dot text-[#FF5400]"></i> <span class="font-bold">Bangalore</span>';
      else if (remote === 'mumbai') locHtml = '<i class="fa-solid fa-location-dot text-[#FF5400]"></i> <span class="font-bold">Mumbai</span>';
      else if (remote === 'pune') locHtml = '<i class="fa-solid fa-location-dot text-[#FF5400]"></i> <span class="font-bold">Pune</span>';
      else if (remote === 'chennai') locHtml = '<i class="fa-solid fa-location-dot text-[#FF5400]"></i> <span class="font-bold">Chennai</span>';

      // Seniority badge
      let senHtml = '<i class="fa-solid fa-user-graduate"></i> All Seniority';
      if (fresher === 'fresher_only') senHtml = '<i class="fa-solid fa-graduation-cap text-emerald-600"></i> <span class="font-bold text-emerald-700">Strict Freshers Only</span>';
      else if (fresher === 'entry_level') senHtml = '<i class="fa-solid fa-graduation-cap text-[#FF5400]"></i> <span class="font-bold text-[#FF5400]">Entry-Level (0-2 Yrs)</span>';

      // Score badge
      let scoreHtml = `<i class="fa-solid fa-bolt text-amber-500"></i> Score >= ${score}`;
      if (score === '0') scoreHtml = '<i class="fa-solid fa-bolt text-slate-400"></i> All Scores';

      const bSite = document.getElementById('badgeFilterSite');
      const bDate = document.getElementById('badgeFilterDate');
      const bLoc = document.getElementById('badgeFilterLoc');
      const bSen = document.getElementById('badgeFilterSeniority');
      const bScore = document.getElementById('badgeFilterScore');
      const btnLabel = document.getElementById('btnSearchTrackLabel');

      if (bSite) bSite.innerHTML = siteHtml;
      if (bDate) bDate.innerHTML = dateHtml;
      if (bLoc) bLoc.innerHTML = locHtml;
      if (bSen) bSen.innerHTML = senHtml;
      if (bScore) bScore.innerHTML = scoreHtml;
      if (btnLabel) btnLabel.innerText = siteBtnLabel;
    }

    async function fetchJobs() {
      document.getElementById('loadingIndicator').classList.remove('hidden');
      document.getElementById('jobsList').classList.add('hidden');
      document.getElementById('emptyNotice').classList.add('hidden');

      try {
        const res = await fetch('/api/jobs');
        if (!res.ok) throw new Error('HTTP ' + res.status);
        allJobs = await res.json();
        updateTrackTotals(allJobs);
        applyFilters();
      } catch (e) {
        console.error("Error loading jobs:", e);
        document.getElementById('emptyNotice').classList.remove('hidden');
        document.getElementById('emptyNotice').innerHTML = `
          <div class="p-6 text-center">
            <i class="fa-solid fa-triangle-exclamation text-amber-500 text-3xl mb-2"></i>
            <h4 class="font-display font-bold text-lg text-slate-800">Failed to load jobs</h4>
            <p class="text-xs text-slate-500 mt-1">${escapeHtml(e.message)}</p>
          </div>
        `;
      } finally {
        document.getElementById('loadingIndicator').classList.add('hidden');
      }
    }

    function updateTrackTotals(jobs) {
      const devCount = jobs.filter(j => j.track === 'development').length;
      const dataCount = jobs.filter(j => j.track === 'data').length;

      const cAll = document.getElementById('countAll');
      const cDev = document.getElementById('countDev');
      const cData = document.getElementById('countData');

      if (cAll) cAll.innerText = jobs.length;
      if (cDev) cDev.innerText = devCount;
      if (cData) cData.innerText = dataCount;
    }

    function updateFilteredStats(filtered) {
      document.getElementById('statTotal').innerText = filtered.length;
      document.getElementById('statLinkedIn').innerText = filtered.filter(j => j.site === 'linkedin').length;
      document.getElementById('statSecondary').innerText = filtered.filter(j => j.site === 'naukri' || j.site === 'indeed').length;
      document.getElementById('statFresher').innerText = filtered.filter(j => j.fresher_category !== 'experienced').length;
    }

    function applyFilters() {
      const term = document.getElementById('searchInput').value.toLowerCase().trim();
      const site = document.getElementById('siteFilter').value;
      const dateVal = document.getElementById('dateFilter').value;
      const fresher = document.getElementById('fresherFilter').value;
      const remote = document.getElementById('remoteFilter').value;
      const minScore = parseInt(document.getElementById('scoreFilter').value) || 0;

      const filtered = allJobs.filter(j => {
        const matchTrack = (activeTrack === 'all') || (j.track === activeTrack);
        
        let matchTerm = true;
        if (term) {
          const t = (j.title || '').toLowerCase();
          const c = (j.company || '').toLowerCase();
          const l = (j.location || '').toLowerCase();
          const s = (j.skills || '').toLowerCase();
          const d = (j.description || '').toLowerCase();
          matchTerm = t.includes(term) || c.includes(term) || l.includes(term) || s.includes(term) || d.includes(term);
        }

        const matchSite = (site === 'all') || (j.site === site);

        let matchFresher = true;
        if (fresher === 'fresher_only') {
          matchFresher = (j.fresher_category === 'confirmed' || j.fresher_category === 'likely');
        } else if (fresher === 'entry_level') {
          matchFresher = (j.fresher_category !== 'experienced');
        }
        
        let matchDate = true;
        if (dateVal !== 'all') {
          const maxHours = parseInt(dateVal);
          const rawDate = j.date_posted || j.first_seen_at;
          if (rawDate) {
            const jobTime = new Date(rawDate).getTime();
            if (!isNaN(jobTime)) {
              const diffHours = (Date.now() - jobTime) / (1000 * 60 * 60);
              matchDate = diffHours <= (maxHours + 24);
            }
          }
        }

        let matchRemote = true;
        const locLower = (j.location || '').toLowerCase();
        if (remote === 'remote') {
          matchRemote = Boolean(j.is_remote);
        } else if (remote === 'hyderabad') {
          matchRemote = locLower.includes('hyderabad') || locLower.includes('secunderabad') || locLower.includes('telangana');
        } else if (remote === 'bangalore') {
          matchRemote = locLower.includes('bangalore') || locLower.includes('bengaluru') || locLower.includes('karnataka');
        } else if (remote === 'mumbai') {
          matchRemote = locLower.includes('mumbai') || locLower.includes('bombay') || locLower.includes('navi mumbai');
        } else if (remote === 'pune') {
          matchRemote = locLower.includes('pune');
        } else if (remote === 'chennai') {
          matchRemote = locLower.includes('chennai') || locLower.includes('madras') || locLower.includes('tamil nadu');
        }

        const matchScore = (j.relevance_score || 0) >= minScore;
        return matchTrack && matchTerm && matchSite && matchDate && matchFresher && matchRemote && matchScore;
      });

      updateFilteredStats(filtered);
      renderJobs(filtered);
    }

    function renderJobs(jobs) {
      const listEl = document.getElementById('jobsList');
      const emptyEl = document.getElementById('emptyNotice');

      if (!jobs || jobs.length === 0) {
        listEl.classList.add('hidden');
        emptyEl.classList.remove('hidden');
        return;
      }

      emptyEl.classList.add('hidden');
      listEl.classList.remove('hidden');

      listEl.innerHTML = jobs.map(j => {
        let siteBadge = '';
        if (j.site === 'linkedin') siteBadge = '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-bold badge-linkedin border border-[#111]"><i class="fa-brands fa-linkedin-in mr-1"></i>LinkedIn</span>';
        else if (j.site === 'naukri') siteBadge = '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-bold badge-naukri border border-[#111]">Naukri</span>';
        else siteBadge = '<span class="px-2.5 py-0.5 rounded-full text-[11px] font-bold badge-indeed border border-[#111]">Indeed</span>';

        let fresherBadge = '';
        if (j.fresher_category === 'confirmed') fresherBadge = '<span class="px-2 py-0.5 rounded-full text-[11px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-300"><i class="fa-solid fa-graduation-cap mr-1"></i>Fresher</span>';
        else if (j.fresher_category === 'likely') fresherBadge = '<span class="px-2 py-0.5 rounded-full text-[11px] font-bold bg-teal-100 text-teal-800 border border-teal-300">Junior (0-2 Yrs)</span>';

        let remoteBadge = j.is_remote ? '<span class="px-2 py-0.5 rounded-full text-[11px] font-bold bg-violet-100 text-violet-800 border border-violet-300"><i class="fa-solid fa-house-laptop mr-1"></i>Remote</span>' : '';

        const score = j.relevance_score || 0;
        const scoreBadge = `<span class="px-2 py-0.5 rounded-full text-[11px] font-bold ${score >= 85 ? 'bg-amber-100 text-amber-900 border border-amber-300' : 'bg-slate-100 text-slate-800 border border-slate-300'}"><i class="fa-solid fa-bolt text-amber-500 mr-1"></i>${score}/100</span>`;

        // Render skill chips if available
        let skillsHtml = '';
        if (j.skills) {
          const skillsList = j.skills.split(',').map(s => s.trim()).filter(Boolean).slice(0, 4);
          if (skillsList.length > 0) {
            skillsHtml = `
              <div class="flex flex-wrap gap-1.5 mt-3 pt-3 border-t border-[#F0E6DE]">
                ${skillsList.map(s => `<span class="px-2 py-0.5 rounded text-[11px] font-semibold bg-[#F9E2E1] text-[#111111] border border-[#EACECB]">${escapeHtml(s)}</span>`).join('')}
              </div>
            `;
          }
        }

        return `
          <div class="job-card p-5 flex flex-col justify-between">
            <div>
              <div class="flex items-center justify-between gap-2 mb-3">
                ${siteBadge}
                <div class="flex gap-1.5 items-center">
                  ${scoreBadge}
                  ${fresherBadge}
                  ${remoteBadge}
                </div>
              </div>
              <h3 class="font-display font-bold text-[#111111] text-base leading-snug line-clamp-2 hover:text-[#FF5400] transition">
                <a href="${j.job_url}" target="_blank" rel="noopener noreferrer">${escapeHtml(j.title)}</a>
              </h3>
              <p class="text-sm font-semibold text-[#554D47] mt-1.5 flex items-center gap-1.5">
                <i class="fa-regular fa-building text-[#998A80]"></i> ${escapeHtml(j.company || 'Confidential')}
              </p>
              <p class="text-xs text-[#776D66] mt-1 flex items-center gap-1.5 font-medium">
                <i class="fa-solid fa-location-dot text-[#FF5400]"></i> ${escapeHtml(j.location || 'Hyderabad, Telangana, India')}
              </p>
              ${j.date_posted ? `<p class="text-[11px] text-[#887C74] mt-1 flex items-center gap-1"><i class="fa-regular fa-clock text-[#998A80]"></i> Posted: ${j.date_posted}</p>` : ''}
              ${skillsHtml}
            </div>

            <div class="mt-4 pt-3 flex justify-between items-center border-t border-[#F0E6DE]">
              <span class="text-[11px] font-bold text-[#776D66] uppercase tracking-wider">
                ${j.site === 'linkedin' ? 'Direct Listing' : 'Aggregated'}
              </span>
              <a href="${j.job_url}" target="_blank" rel="noopener noreferrer" class="btn-pill px-3.5 py-1.5 text-xs font-bold flex items-center gap-1.5 hover:bg-[#FF5400] hover:text-white hover:border-[#111]">
                <span>Apply</span>
                <span class="text-sm">↗</span>
              </a>
            </div>
          </div>
        `;
      }).join('');
    }

    function triggerCurrentTrackSearch() {
      const category = activeTrack === 'all' ? 'development' : activeTrack;
      triggerTrackSearch(category);
    }

    async function triggerTrackSearch(category) {
      const btn = document.getElementById('btnSearchTrack');
      const progressBox = document.getElementById('searchProgressBox');
      const progressTitle = document.getElementById('progressTitle');
      const progressSub = document.getElementById('progressSubtitle');

      const siteVal = document.getElementById('siteFilter').value;
      const dateVal = document.getElementById('dateFilter').value;
      const remoteVal = document.getElementById('remoteFilter').value;
      const fresherVal = document.getElementById('fresherFilter').value;
      const scoreVal = parseInt(document.getElementById('scoreFilter').value) || 70;
      const keywordVal = document.getElementById('searchInput').value.trim();

      let sites = ['linkedin'];
      let siteNameDesc = 'LinkedIn Only';
      if (siteVal === 'all') {
        sites = ['linkedin', 'naukri', 'indeed'];
        siteNameDesc = 'All Sources';
      } else if (siteVal === 'naukri') {
        sites = ['naukri'];
        siteNameDesc = 'Naukri Only';
      } else if (siteVal === 'indeed') {
        sites = ['indeed'];
        siteNameDesc = 'Indeed Only';
      }

      let location = 'Hyderabad, Telangana, India';
      let isRemote = false;
      let locDesc = 'in Hyderabad';
      if (remoteVal === 'remote') {
        location = 'India';
        isRemote = true;
        locDesc = 'Remote (India)';
      } else if (remoteVal === 'all') {
        location = 'India';
        locDesc = 'across India';
      } else if (remoteVal === 'hyderabad') {
        location = 'Hyderabad, Telangana, India';
        locDesc = 'in Hyderabad';
      } else if (remoteVal === 'bangalore') {
        location = 'Bengaluru, Karnataka, India';
        locDesc = 'in Bangalore';
      } else if (remoteVal === 'mumbai') {
        location = 'Mumbai, Maharashtra, India';
        locDesc = 'in Mumbai';
      } else if (remoteVal === 'pune') {
        location = 'Pune, Maharashtra, India';
        locDesc = 'in Pune';
      } else if (remoteVal === 'chennai') {
        location = 'Chennai, Tamil Nadu, India';
        locDesc = 'in Chennai';
      }

      let hoursOld = 72;
      let dateDesc = '';
      if (dateVal === '24') {
        hoursOld = 24;
        dateDesc = ' • Past 24h';
      } else if (dateVal === '72') {
        hoursOld = 72;
        dateDesc = ' • Past 3 Days';
      } else if (dateVal === '168') {
        hoursOld = 168;
        dateDesc = ' • Past Week';
      } else if (dateVal === '720') {
        hoursOld = 720;
        dateDesc = ' • Past Month';
      }

      const fresherOnly = (fresherVal === 'fresher_only');
      const fresherDesc = fresherOnly ? ' • Fresher/Intern Only' : '';
      const keywordDesc = keywordVal ? ` (Filtered by keyword: "${keywordVal}")` : '';

      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner animate-spin"></i> Searching...';
      progressBox.classList.remove('hidden');
      progressTitle.innerText = `Searching target roles on [${siteNameDesc}] ${locDesc}${fresherDesc}${dateDesc}${keywordDesc}...`;
      progressSub.innerText = `Applying filters: Sources=${siteNameDesc}, Posted Window=${hoursOld}h, Min Score=${scoreVal}, Deduplicating into SQLite database. Please wait...`;

      try {
        const res = await fetch('/api/scrape-category', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({
            category: category,
            sites: sites,
            location: location,
            is_remote: isRemote,
            fresher_only: fresherOnly,
            entry_level_only: (fresherVal === 'entry_level'),
            min_score: scoreVal,
            keyword_filter: keywordVal,
            results_per_title: 15,
            hours_old: hoursOld
          })
        });
        const data = await res.json();
        await fetchJobs();
        alert(`Search complete!\nFound ${data.jobs_found} jobs across ${data.titles_searched} target roles on ${siteNameDesc}.\nDatabase updated.`);
      } catch (err) {
        alert("Search error: " + err);
      } finally {
        btn.disabled = false;
        updateActiveFilterBadges();
        progressBox.classList.add('hidden');
      }
    }

    async function executeCustomSearch(e) {
      e.preventDefault();
      const btn = document.getElementById('searchSubmitBtn');
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner animate-spin"></i> Scraping...';

      const sites = [];
      if (document.getElementById('srcLinkedIn').checked) sites.push('linkedin');
      if (document.getElementById('srcNaukri').checked) sites.push('naukri');
      if (document.getElementById('srcIndeed').checked) sites.push('indeed');

      const payload = {
        keyword: document.getElementById('modalKeyword').value,
        location: document.getElementById('modalLocation').value,
        results_wanted: parseInt(document.getElementById('modalResults').value) || 15,
        hours_old: parseInt(document.getElementById('modalHours').value) || 72,
        sites: sites
      };

      try {
        const res = await fetch('/api/scrape', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        closeSearchModal();
        await fetchJobs();
      } catch (err) {
        alert("Search failed: " + err);
      } finally {
        btn.disabled = false;
        btn.innerHTML = '<span>Start Scraping</span><span class="text-sm">↗</span>';
      }
    }

    // Initialize track & active filters on startup
    selectTrack('development');
    updateActiveFilterBadges();
    fetchJobs();
  </script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/assets/<path:filename>")
def serve_assets(filename):
    assets_dir = Path(__file__).parent / "ui design" / "assets"
    return send_from_directory(assets_dir, filename)


@app.route("/api/export-csv")
def export_csv():
    csv_path = Path("output/jobs.csv")
    if not csv_path.exists():
        all_df = db.fetch_all(min_score=0)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        all_df.to_csv(csv_path, index=False)
    return send_from_directory(csv_path.parent, csv_path.name, as_attachment=True)


def sanitize_record_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return None
    if pd.isna(val):
        return None
    return val


def sanitize_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned_records = []
    for rec in records:
        cleaned = {k: sanitize_record_value(v) for k, v in rec.items()}
        cleaned["track"] = classify_track(cleaned.get("title"))
        cleaned_records.append(cleaned)
    return cleaned_records


@app.route("/api/jobs")
def get_jobs():
    if not DB_PATH.exists():
        return jsonify([])
    min_score = int(request.args.get("min_score", 0))
    df = db.fetch_all(min_score=min_score)
    records = df.to_dict("records")
    cleaned = sanitize_records(records)
    return jsonify(cleaned)


@app.route("/api/scrape", methods=["POST"])
def run_scrape():
    data = request.json or {}
    keyword = data.get("keyword", "Java Developer")
    location = data.get("location", "Hyderabad, Telangana, India")
    results = int(data.get("results_wanted", 10))
    hours = int(data.get("hours_old", 72))
    sites = data.get("sites", ["linkedin", "naukri", "indeed"])
    is_remote = bool(data.get("is_remote", False))
    fresher_only = bool(data.get("fresher_only", False))
    entry_level_only = bool(data.get("entry_level_only", False))
    min_score = int(data.get("min_score", 70))

    jobs_df = scrape_jobs(
        site_name=sites,
        search_term=keyword,
        location=location,
        is_remote=is_remote,
        country_indeed=Country.INDIA,
        results_wanted=results,
        hours_old=hours,
        verbose=1,
    )

    if not jobs_df.empty:
        db.upsert_jobs(jobs_df, min_score=min_score, fresher_only=fresher_only, entry_level_only=entry_level_only)
        csv_path = Path("output/jobs.csv")
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        all_verified = db.fetch_all(min_score=min_score)
        all_verified.to_csv(csv_path, index=False)

    return jsonify({
        "status": "success",
        "jobs_found": len(jobs_df),
    })


@app.route("/api/scrape-category", methods=["POST"])
def run_scrape_category():
    data = request.json or {}
    category = data.get("category", "development").lower()
    location = data.get("location", "Hyderabad, Telangana, India")
    sites = data.get("sites", ["linkedin", "naukri", "indeed"])
    results_per_title = int(data.get("results_per_title", 15))
    hours = int(data.get("hours_old", 72))
    is_remote = bool(data.get("is_remote", False))
    fresher_only = bool(data.get("fresher_only", False))
    entry_level_only = bool(data.get("entry_level_only", False))
    min_score = int(data.get("min_score", 70))
    keyword_filter = str(data.get("keyword_filter", "")).strip().lower()

    if category == "development":
        target_titles = list(DEVELOPMENT_ROLES)
    else:
        target_titles = list(DATA_ROLES)

    # If the user typed a keyword in the filter input, refine the target roles
    if keyword_filter:
        filtered = [t for t in target_titles if keyword_filter in t.lower()]
        if filtered:
            target_titles = filtered

    # If user selected Fresher / Intern Only, prioritize fresher-specific titles
    if fresher_only:
        fresher_kws = ["intern", "junior", "associate", "entry", "graduate", "sde i", "trainee"]
        fresher_specific = [t for t in target_titles if any(k in t.lower() for k in fresher_kws)]
        if fresher_specific:
            other_roles = [t for t in target_titles if t not in fresher_specific]
            target_titles = fresher_specific + other_roles

    all_dfs = []
    total_found = 0

    # Execute search across target titles with active filter parameters
    for title in target_titles:
        try:
            df = scrape_jobs(
                site_name=sites,
                search_term=title,
                location=location,
                is_remote=is_remote,
                country_indeed=Country.INDIA,
                results_wanted=results_per_title,
                hours_old=hours,
                verbose=0,
            )
            if not df.empty:
                all_dfs.append(df)
                total_found += len(df)
        except Exception as e:
            app.logger.warning(f"Error scraping {title}: {e}")
        time.sleep(1.0)  # Gentle pacing between titles to preserve IP limits

    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        db.upsert_jobs(combined, min_score=min_score, fresher_only=fresher_only, entry_level_only=entry_level_only)
        csv_path = Path("output/jobs.csv")
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        all_verified = db.fetch_all(min_score=min_score)
        all_verified.to_csv(csv_path, index=False)

    return jsonify({
        "status": "success",
        "category": category,
        "titles_searched": len(target_titles),
        "jobs_found": total_found,
        "sites": sites,
        "location": location,
        "is_remote": is_remote,
        "fresher_only": fresher_only,
        "min_score": min_score,
    })


if __name__ == "__main__":
    import threading
    import webbrowser

    print("========================================================")
    print("  Job Scraper India Web Dashboard Starting...")
    print("  Open your browser at: http://127.0.0.1:5000")
    print("========================================================")
    threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
    app.run(host="127.0.0.1", port=5000, debug=False)
