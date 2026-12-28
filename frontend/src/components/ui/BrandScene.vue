<template>
  <svg class="brand-scene" viewBox="0 0 640 430" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="parcel-top" x2="0.85" y2="1">
        <stop stop-color="#e4f5ff" /><stop offset="1" stop-color="#81baff"/>
      </linearGradient>
      <linearGradient id="parcel-front" x2=".9" y2="1">
        <stop stop-color="#60acff"/><stop offset="1" stop-color="#2463eb"/>
      </linearGradient>
      <linearGradient id="parcel-side" x2=".15" y2="1">
        <stop stop-color="#3684ff"/><stop offset="1" stop-color="#1940bc"/>
      </linearGradient>
      <filter id="scene-shadow" x="-60%" y="-60%" width="240%" height="250%">
        <feDropShadow dx="0" dy="14" stdDeviation="13" flood-color="#183f9d" flood-opacity=".15"/>
      </filter>
      <clipPath id="product-photo"><rect width="178" height="137" rx="10" /></clipPath>
      <clipPath id="video-photo"><rect width="172" height="98" rx="10" /></clipPath>
      <path id="glint" d="M0-16Q1-1 15 0 1 1 0 16-1 1-15 0-1-1 0-16" fill="#347aff" />
    </defs>
    <ellipse cx="308" cy="219" rx="297" ry="116" transform="rotate(-19 308 219)" stroke="#94bfff" stroke-width="1.5" stroke-dasharray="6 7"/>
    <ellipse cx="321" cy="216" rx="281" ry="148" transform="rotate(21 321 216)" stroke="#fff" stroke-width="2"/>
    <circle cx="394" cy="83" r="5" fill="#82b8fc"/>
    <circle cx="76" cy="229" r="6" stroke="white" stroke-width="4"/>
    <circle cx="548" cy="217" r="5" fill="#729eff"/>
    <use href="#glint" transform="translate(270 61)"/>
    <use href="#glint" transform="translate(292 43) scale(.55)"/>
    <use href="#glint" transform="translate(380 388) scale(.8)"/>
    <g filter="url(#scene-shadow)" transform="translate(32 76) rotate(-11 90 67)">
      <rect x="-9" y="-9" width="196" height="155" rx="17" fill="white"/>
      <image href="/bg_img/digital.jpg" width="178" height="137" clip-path="url(#product-photo)" preserveAspectRatio="xMaxYMid slice" />
      <rect x="10" y="10" width="28" height="28" rx="7" fill="white"/>
      <path d="M17 17h14v14H17zM17 28l5-5 4 4 2-2 3 3m-4-8h.5" stroke="#b67605" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"/>
    </g>
    <g transform="translate(420 49) rotate(9 70 70)" filter="url(#scene-shadow)">
      <rect width="155" height="143" rx="16" fill="white"/>
      <path d="M20 28h28m-14 0v27m-6 0h12m-20-21v-6m28 6v-6" stroke="#2760e9" stroke-width="4" stroke-linecap="round"/>
      <path d="M22 77h111m-111 18h94m-94 18h59" stroke="#d6e5ff" stroke-width="8" stroke-linecap="round"/>
      <use href="#glint" transform="translate(121 39) scale(.8)"/>
    </g>
    <g filter="url(#scene-shadow)">
      <path d="m195 172 117-60q8-4 16 0l117 60-125 69z" fill="url(#parcel-top)"/>
      <path d="m195 172 125 64v140l-117-61q-8-4-8-12z" fill="url(#parcel-front)"/>
      <path d="m445 172-125 64v140l117-61q8-4 8-12z" fill="url(#parcel-side)"/>
      <path d="m243 147 28-14 125 64v45l-8-2-6 8-6-2-8 9v-44z" fill="white" fill-opacity=".82"/>
      <path d="m195 172 125 64 125-64" stroke="white" stroke-opacity=".6" stroke-width="2"/>
      <path d="m320 237 0 139" stroke="#accfff" stroke-opacity=".4" stroke-width="2"/>
      <g transform="matrix(1.16 .59 0 1.17 216 202)">
        <path d="m9 68 19-38h10l20 38H44L33 45 22 68H9Z" fill="white"/>
        <path d="m28 64 22-15" stroke="#bcf4ff" stroke-width="7" stroke-linecap="round"/>
        <circle cx="52" cy="47" r="6" fill="#bcf4ff"/>
      </g>
      <path d="m341 323 27-14m-27 3 13-7" stroke="#92caff" stroke-width="4" stroke-linecap="round"/>
    </g>
    <g filter="url(#scene-shadow)" transform="translate(424 265) rotate(-8 86 49)">
      <rect x="-8" y="-8" width="188" height="114" rx="17" fill="white"/>
      <image href="/bg_img/outdoor.jpg" width="172" height="98" clip-path="url(#video-photo)" preserveAspectRatio="xMidYMid slice" />
      <circle cx="86" cy="49" r="21" fill="#142241" fill-opacity=".4" stroke="white" stroke-width="2"/>
      <path d="m81 40 14 9-14 9z" fill="white" stroke="white" stroke-linejoin="round" stroke-width="2"/>
    </g>
    <g filter="url(#scene-shadow)" transform="translate(91 280) rotate(9 33 33)">
      <rect width="66" height="66" rx="17" fill="white"/>
      <path d="m33 12 18 7v12q0 14-18 23-18-9-18-23V19z" fill="#17bc99"/>
      <path d="m24 32 6 6 12-13" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
  </svg>
</template>
