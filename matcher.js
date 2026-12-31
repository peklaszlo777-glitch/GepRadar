/*
 * GépRadar HU·SK — EAN/GTIN + Manufacturer Model Normalization & Matching Module.
 *
 * Pure zero-dependency JavaScript (works in browsers & Node.js tests).
 * Matching priority:
 *   1. Primary: Validated EAN / GTIN code (EAN-8, UPC-A -> EAN-13, EAN-13, GTIN-14).
 *   2. Secondary (when EAN absent or unmatched): Normalized manufacturer model code
 *      (lowercase, whitespace/hyphens/slashes/dots removed, regional suffixes normalized
 *       for Bosch/Siemens, Electrolux/AEG, Whirlpool/Indesit/Hotpoint, Samsung, LG, Philips).
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ProductMatcher = api;
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  const KNOWN_BRANDS = [
    ["De'Longhi", ["de'longhi", 'delonghi', 'de longhi']],
    ['Bosch', ['bosch']],
    ['Siemens', ['siemens']],
    ['AEG', ['aeg']],
    ['Electrolux', ['electrolux']],
    ['LG', ['lg']],
    ['Samsung', ['samsung']],
    ['Whirlpool', ['whirlpool']],
    ['Beko', ['beko']],
    ['Gorenje', ['gorenje']],
    ['Hisense', ['hisense']],
    ['Haier', ['haier']],
    ['Candy', ['candy']],
    ['Hoover', ['hoover']],
    ['Miele', ['miele']],
    ['Liebherr', ['liebherr']],
    ['Indesit', ['indesit']],
    ['Zanussi', ['zanussi']],
    ['Amica', ['amica']],
    ['Mora', ['mora']],
    ['Teka', ['teka']],
    ['Philco', ['philco']],
    ['Concept', ['concept']],
    ['ECG', ['ecg']],
    ['Sencor', ['sencor']],
    ['ETA', ['eta']],
    ['Philips', ['philips']],
    ['Krups', ['krups']],
    ['Saeco', ['saeco']],
    ['Jura', ['jura']],
    ['Nivona', ['nivona']],
    ['Melitta', ['melitta']],
    ['Sage', ['sage']],
    ['Dyson', ['dyson']],
    ['Roborock', ['roborock']],
    ['Dreame', ['dreame']],
    ['Xiaomi', ['xiaomi', 'mi robot']],
    ['Rowenta', ['rowenta']],
    ['Tefal', ['tefal']],
    ['Ninja', ['ninja']],
    ['Cosori', ['cosori']],
    ['Klarstein', ['klarstein']],
    ['Sharp', ['sharp']],
    ['TCL', ['tcl']],
    ['Midea', ['midea']],
    ['Heinner', ['heinner']],
    ['Faber', ['faber']],
    ['Elica', ['elica']],
    ['Franke', ['franke']],
    ['Cata', ['cata']],
    ['Smeg', ['smeg']],
    ['Hotpoint', ['hotpoint']],
    ['iRobot', ['irobot', 'roomba']],
    ['Ecovacs', ['ecovacs', 'deebot']],
    ['Kärcher', ['kärcher', 'karcher']],
    ['Shark', ['shark']],
    ['Cecotec', ['cecotec']],
    ['Braun', ['braun']],
    ['Konica Minolta', ['konica minolta', 'konica-minolta']],
    ['Brother', ['brother']],
    ['Canon', ['canon']],
    ['Xerox', ['xerox']],
    ['Kyocera', ['kyocera']],
    ['Pantum', ['pantum']],
    ['Lexmark', ['lexmark']],
    ['Epson', ['epson']],
    ['Ricoh', ['ricoh']],
    ['OKI', ['oki']],
    ['HP', ['hewlett-packard', 'hewlett packard', 'hp']]
  ];

  const PRINTER_BRANDS = new Set([
    'HP', 'Brother', 'Canon', 'Xerox', 'Kyocera', 'Pantum',
    'Lexmark', 'Epson', 'OKI', 'Ricoh', 'Konica Minolta'
  ]);

  const BRAND_LOOKUP = [];
  for (const [canon, aliases] of KNOWN_BRANDS) {
    for (const a of aliases) BRAND_LOOKUP.push([a, canon]);
  }
  BRAND_LOOKUP.sort((a, b) => b[0].length - a[0].length);

  const STOP_TOKENS = new Set([
    'A', 'B', 'C', 'D', 'E', 'F', 'G', 'A+', 'A++', 'A+++', '2IN1', '3IN1', '4IN1', '5IN1', '6IN1',
    '3D', '4D', '6TH', 'WIFI', 'WI-FI', 'LED', 'LCD', 'TFT', 'XXL', 'XL', 'SLIM', 'PRO', 'MAX', 'PLUS',
    'MINI', 'LITE', 'NEO', 'ECO', 'EVO', 'AIR', 'NEW', 'TOP', 'SET', 'EU', 'HU', 'SK', 'CZ', 'CE',
    'INOX', 'WHITE', 'BLACK', 'SILVER', 'GREY', 'GRAY', 'DARK', 'BEIGE', 'RED', 'BLUE', 'GOLD', 'TITAN',
    'SERIE2', 'SERIE4', 'SERIE6', 'SERIE8', 'SERIES2', 'SERIES4', 'SERIES6', 'SERIES8',
    '1000', '1200', '1400', '1500', '1600', '2023', '2024', '2025', '2026', '2027',
    'NOFROST', 'TOTALNOFROST', 'STEAM', 'DIRECTDRIVE', 'INVERTER', 'SENSICARE', 'PROSENSE',
    'MAGNIFICA', 'DINAMICA', 'PERFECTA', 'ELETTA', 'LATTEGO', 'AIRFRYER', 'DUAL', 'BASKET',
    'UNLIMITED', 'DETECT', 'ABSOLUTE', 'COMPLETE', 'COMPACT', 'SILENCE', 'POWER', 'TURBO',
    'FLEX', 'SMART', 'HOME', 'CONNECT', 'CARE', 'CLEAN', 'FRESH', 'DRY', 'WASH', 'SENSE',
    '6KG', '7KG', '8KG', '9KG', '10KG', '11KG', '12KG', '45CM', '50CM', '55CM', '60CM', '70CM', '80CM', '90CM',
    '15BAR', '19BAR', '20BAR', '18V', '21V', '25V', '60L', '65L', '70L', '71L', '72L', '77L',
    '1400RPM', '1200RPM', '1000RPM', '230V', '50HZ', '1000W', '1200W', '1400W', '1500W', '1800W', '2000W', '2200W',
    'A3', 'A4', 'A5', 'USB', 'USB2', 'USB3', 'LAN', 'ADF', 'MFP', 'SFP', 'PCL', 'PCL6', 'PS3',
    'RAM', 'DPI', 'PPM', '1GB', '2GB', '4GB', '64MB', '128MB', '256MB', '512MB', '1024MB',
    '600DPI', '1200DPI', '2400DPI', '1200X1200', '600X600', '2400X600',
    'DUPLEX', 'MONO', 'COLOR', 'COLOUR', 'LASER', 'LASERJET', 'ISENSYS', 'ECOSYS',
    'VERSALINK', 'WORKCENTRE', 'PHASER', 'BIZHUB', 'XPRESS', 'AIRPRINT', 'ALLINONE',
    '1000STR', '1500STR', '2000STR', '3000STR', '5000STR'
  ]);

  function isValidGtinChecksum(digits) {
    if (!digits || !/^\d+$/.test(digits)) return false;
    if (![8, 12, 13, 14].includes(digits.length)) return false;
    if (/^0+$/.test(digits)) return false;
    const body = digits.slice(0, -1);
    const check = parseInt(digits[digits.length - 1], 10);
    let sum = 0;
    for (let i = 0; i < body.length; i++) {
      const ch = parseInt(body[body.length - 1 - i], 10);
      sum += ch * (i % 2 === 0 ? 3 : 1);
    }
    const expected = (10 - (sum % 10)) % 10;
    return expected === check;
  }

  function normalizeEan(raw) {
    if (raw === null || raw === undefined) return '';
    const digits = String(raw).replace(/\D+/g, '');
    if (!isValidGtinChecksum(digits)) return '';
    if (digits.length === 12) return '0' + digits;
    if (digits.length === 14 && digits.startsWith('0')) return digits.slice(1);
    return digits;
  }

  function detectBrand(title, hintBrand) {
    if (hintBrand) {
      const hb = String(hintBrand).trim().toLowerCase();
      for (const [alias, canon] of BRAND_LOOKUP) {
        if (hb === alias) return canon;
        if (alias.length <= 3) {
          const esc = alias.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
          if (new RegExp(`(?:^|[\\s\\-/,(])${esc}(?:$|[\\s\\-/,)])`).test(' ' + hb + ' ')) return canon;
        } else if (hb.includes(alias)) {
          return canon;
        }
      }
    }
    const low = ' ' + String(title || '').toLowerCase() + ' ';
    for (const [alias, canon] of BRAND_LOOKUP) {
      const esc = alias.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      if (new RegExp(`(?:^|[\\s\\-/,(])${esc}(?:$|[\\s\\-/,)])`).test(low)) {
        return canon;
      }
    }
    return hintBrand ? String(hintBrand).trim() : '';
  }

  function detectCategory(title, hintCat) {
    const known = new Set([
      'mosogep', 'szaritogep', 'huto', 'fagyaszto', 'mosogatogep', 'suto',
      'fozolap', 'tuzhely', 'paraelszivo', 'mikro', 'robotporszivo',
      'porszivo', 'kavefozo', 'airfryer', 'lezernyomtato'
    ]);
    const hc = String(hintCat || '').trim().toLowerCase();
    if (known.has(hc)) return hc;
    const low = `${hc} ${String(title || '').toLowerCase()}`;
    if (
      /lézernyomtató|lezernyomtato|lézer nyomtató|lezer nyomtato|laserová tlačiareň|laserova tlaciaren|laserové tlačiarne|laserove tlaciarne|laserová tiskárna|laserova tiskarna|laserová multifunk|laserova multifunk|laserové multifunk|laserove multifunk|laserjet|i-sensys|isensys|ecosys|versalink|bizhub|pantum/.test(low) ||
      (/(nyomtató|nyomtato|tlačiareň|tlaciaren|tiskárna|tiskarna|printer)/.test(low) && /(lézer|lezer|laser|hl-l|dcp-l|mfc-l|hl-1|dcp-1|lbp)/.test(low))
    ) {
      return 'lezernyomtato';
    }
    if (/robotporszív|robotporsziv|robotický vysávač|roboticky vysavac|roborock|roomba|deebot/.test(low)) return 'robotporszivo';
    if (/porszív|porsziv|vysávač|vysavac|tyčový|állóporszívó/.test(low)) return 'porszivo';
    if (/(szárítógép|szaritogep|sušička|susicka)/.test(low) && !/(mosó-szárító|moso-szarito|práčka so sušičkou)/.test(low)) return 'szaritogep';
    if (/mosógép|mosogep|mosó-szárító|práčka|pracka/.test(low)) return 'mosogep';
    if (/mosogatógép|mosogatogep|umývačka|umyvacka|myčka/.test(low)) return 'mosogatogep';
    if (/fagyasztószekrény|fagyasztóláda|fagyaszto|mraznička|mraznicka|mrazák/.test(low)) return 'fagyaszto';
    if (/hűtő|huto|chladnička|chladnicka|side by side|nofrost/.test(low)) return 'huto';
    if (/mikrohullám|mikrohullam|mikrovlnn|mikró/.test(low)) return 'mikro';
    if (/air\s*fryer|forrólevegős|horkovzdušn|fritéza|friteza/.test(low)) return 'airfryer';
    if (/kávéfőző|kavefozo|kávovar|kavovar|espresso|espresszó/.test(low)) return 'kavefozo';
    if (/páraelszívó|paraelszivo|odsávač|odsavac|digestor/.test(low)) return 'paraelszivo';
    if (/főzőlap|fozolap|varná doska|varna doska|indukciós lap/.test(low)) return 'fozolap';
    if (/tűzhely|tuzhely|sporák|sporak/.test(low)) return 'tuzhely';
    if (/sütő|suto|rúra|rura|trouba/.test(low)) return 'suto';
    return 'mosogep';
  }

  function normalizeModel(rawModel, brand) {
    const raw = String(rawModel || '').trim();
    if (!raw) return '';
    const b = String(brand || '').trim().toLowerCase();

    let rawClean = raw;
    if (b === 'bosch' || b === 'siemens') {
      rawClean = rawClean.replace(/\/\d{2}$/, '');
    } else if (b === 'lg') {
      rawClean = rawClean.replace(/\.[a-z0-9]{2,10}$/i, '');
    } else if (b === 'samsung') {
      rawClean = rawClean.replace(/\/(?:xeh|xeo|xeg|xeu|xec|eo|ef|le|eh|eu|u[234]|ee|cs|sk|hu|pl)$/i, '');
    } else if (b === 'whirlpool' || b === 'indesit' || b === 'hotpoint') {
      rawClean = rawClean.replace(/\s*\/\s*(?:n|1|2|eu|ee|cs|hu|sk)$/i, '');
    } else if (b === 'hp') {
      rawClean = rawClean.replace(/#[a-z0-9]{2,5}$/i, '');
    }

    rawClean = rawClean.replace(/\/(?:eu|hu|sk|cz|cs|ee|pl|de)$/i, '');

    let m = rawClean.replace(/[\s\-/_.,()]+/g, '').toLowerCase();
    if (m.length < 4) return m;

    if (b === 'bosch' || b === 'siemens') {
      if (m.length >= 9) {
        const m2 = m.replace(/(?:by|cs|eu|oe|de|pl|sk|hu|ee|ua|ch|gb|it|fr|es|nl|be|at)$/, '');
        if (m2.length >= 7) m = m2;
      }
    } else if (b === 'electrolux' || b === 'aeg') {
      if (m.length >= 9) {
        const m2 = m.replace(/(?:eu|ee|hu|sk|cs|pl)$/, '');
        if (m2.length >= 7) m = m2;
      }
      if (b === 'electrolux' && /^ew[0-9a-z]{6,}[ce]$/.test(m) && !/(?:cc|ee|ce)$/.test(m)) {
        m = m.slice(0, -1);
      }
    } else if (b === 'whirlpool' || b === 'indesit' || b === 'hotpoint') {
      const m2 = m.replace(/(?:eun|eu1|eu2|eu|ee|cs|sk|hu|pl|de|it|fr|uk)$/, '');
      if (m2.length >= 6) m = m2;
    } else if (b === 'samsung') {
      if (m.length >= 10) {
        const m2 = m.replace(/(?:xeh|xeo|xeg|xeu|xec|eo|ef|le|eh|eu|u4|u3|u2|ee|cs|sk|hu|pl)$/, '');
        if (m2.length >= 8) m = m2;
      }
    } else if (b === 'lg') {
      if (m.length >= 10) {
        const m2 = m.replace(/(?:abwqefs|aesqefs|aeeqpl|abwqpl|aeeq|aeuq|aepq|abwq|eu|ee|cs|hu|sk|cz|pl)$/, '');
        if (m2.length >= 7) m = m2;
      }
    } else if (b === 'philips') {
      if (m.length >= 7 && m.endsWith('00') && /^(?:na|hd|fc|xc|ri|ep)/.test(m)) {
        m = m.slice(0, -2);
      }
    } else if (b === 'brother') {
      if (/^(?:hl|dcp|mfc|fax)/.test(m) && m.length >= 8) {
        const m2 = m.replace(/(?:yj1|rf1|ce1|re1|eu1|zz1|u1)$/, '');
        if (m2.length >= 5) m = m2;
      }
    } else if (b === 'xerox') {
      if (/^[bc](?:225|230|235|305|310|315)/.test(m)) {
        const m2 = m.replace(/(?:vdni|vdnw|vdn|vdw|dni|dnw|dw|dn|v)$/, '');
        if (m2.length >= 4) m = m2;
      } else if (/^(?:[bc]\d{3}|\d{4})/.test(m)) {
        m = m.replace(/v(?=(?:bi|ni|dni|dn|dw)$)/, '').replace(/(?:vdni|vdn|v)$/, '');
      }
    } else if (b === 'canon') {
      if (/^(?:lbp|mf)\d/.test(m) && m.endsWith('eur') && m.length >= 9) {
        m = m.slice(0, -3);
      }
    }

    return m;
  }

  function extractPrinterModel(title, brand) {
    const t = String(title || '').replace(/\+\s*(?:kupón|kupon|ajándék|ajandek|darček|darcek|doprava|extra|cashback|garancia).*$/i, '');
    const b = String(brand || '').trim().toLowerCase();

    if (b === 'brother') {
      const mb = t.match(/\b(HL|DCP|MFC|FAX)[\s-]*([LB]?\d{3,4}[A-Z0-9]{0,7})\b/i);
      if (mb) {
        return `${mb[1].toUpperCase()}-${mb[2].toUpperCase()}`.replace(/(?:YJ1|RF1|CE1|RE1|EU1|ZZ1|U1)$/, '');
      }
    } else if (b === 'hp') {
      const mlj = t.match(/\b(?:Color\s+)?LaserJet(?:\s+(?:Pro|Enterprise|Managed|Tank|Ultra))?(?:\s+MFP)?\s+(M?\d{3,4}[A-Za-z]{0,4})\b/i);
      if (mlj) return mlj[1].toUpperCase();
      const malt = t.match(/\b(?:LaseJet|MFP|HP)\s+(?:Pro\s+)?(?:MFP\s+)?(M?\d{3,4}[A-Za-z]{1,4})\b/i);
      if (malt && !STOP_TOKENS.has(malt[1].toUpperCase())) return malt[1].toUpperCase();
    } else if (b === 'canon') {
      const mc = t.match(/\b(LBP|MF)[\s-]*(\d{3,4}[A-Za-z]{0,4})(?:\s*\/\s*([A-Za-z]))?(?:\s+(II|III))?\b/i);
      if (mc) return `${mc[1]}${mc[2]}${mc[3] || ''}${mc[4] || ''}`.toUpperCase();
    } else if (b === 'xerox') {
      const mxs = t.match(/\b(?:VersaLink|WorkCentre|Phaser)\s*([BC]?\d{3,4}(?:V_?[A-Z]{1,3}|[A-Z]{0,4})?)\b/i);
      if (mxs) return mxs[1].toUpperCase().replace(/V_?(?=(?:BI|NI|DNI|DN|DW)$)/, '').replace(/V$/, '');
      const mx = t.match(/\b([BC]\d{3,4}(?:V_?DNI|V_?DN|V|DNI|DNW|DN|DW|N|W)?)\b/i);
      if (mx && !STOP_TOKENS.has(mx[1].toUpperCase())) return mx[1].toUpperCase().replace(/(?:V_?DNI|V_?DN|V)$/, '');
    } else if (b === 'kyocera') {
      const mk = t.match(/\b((?:PA|MA|FS|TASKalfa|P|M)[\s-]?\d{4}[A-Za-z]{0,5})\b/i);
      if (mk) return mk[1].toUpperCase().replace(/[\s-]+/g, '');
    } else if (b === 'pantum') {
      const mp = t.match(/\b((?:BP|BM|CP|CM|P|M)\d{4}[A-Za-z]{0,4})\b/i);
      if (mp) return mp[1].toUpperCase();
    } else if (b === 'lexmark') {
      const ml = t.match(/\b((?:MB|MC|MS|MX|CS|CX|B|C)\d{3,4}[A-Za-z]{0,5})\b/i);
      if (ml) return ml[1].toUpperCase();
    } else if (b === 'oki') {
      const mo = t.match(/\b((?:MB|MC|ES|B|C)\d{3,4}[A-Za-z]{0,4})\b/i);
      if (mo) return mo[1].toUpperCase();
    } else if (b === 'ricoh') {
      const mr = t.match(/\b((?:SP|MP|IM|P|M)[\s-]?C?\d{3,4}[A-Za-z]{0,4})\b/i);
      if (mr) return mr[1].toUpperCase().replace(/[\s-]+/g, '');
    } else if (b === 'konica minolta') {
      const mkm = t.match(/\bbizhub\s*([C]?\d{3,4}[A-Za-z]{0,3})\b/i);
      if (mkm) return 'BIZHUB' + mkm[1].toUpperCase();
    } else if (b === 'samsung' && /laser|lézer|lezer|xpress|proxpress|nyomtat|tlač/i.test(t)) {
      const ms = t.match(/\b(?:SL-)?([MC]\d{4}[A-Za-z]{0,3})\b/i);
      if (ms) return ms[1].toUpperCase();
    }
    return '';
  }

  function extractModelCode(title, brand, skuHint) {
    if (PRINTER_BRANDS.has(brand) || (brand === 'Samsung' && /laser|lézer|lezer|xpress|nyomtat|tlač/i.test(String(title || '')))) {
      const pmCode = extractPrinterModel(title, brand);
      if (pmCode) return pmCode;
    }
    if (skuHint) {
      const cleaned = String(skuHint).trim().replace(/[^A-Za-z0-9/.\-]/g, '').toUpperCase();
      const alnum = cleaned.replace(/[^A-Z0-9]/g, '');
      if (alnum.length >= 5 && /[A-Z]/.test(alnum) && /\d/.test(alnum)) {
        return cleaned;
      }
    }

    const t = String(title || '').replace(/\+\s*(?:kupón|kupon|ajándék|ajandek|darček|darcek|doprava|extra|cashback|garancia).*$/i, '');

    if (brand === 'Whirlpool') {
      const mw = t.match(/\b(WHC\d{2}|WHK\d{2}|WL|WS|WB|WVH|WBO|WIO|WIC|WFO|WSIO|FFB|TDLR|FFT|AKZ9?|OMR\d{2}|WOI\d{2}|TW\d{2,4})\s*([A-Z0-9]{3,8})(?:\s*(EU\/N|EU|EE|CS|HU|SK))?\b/i);
      if (mw) {
        const code = [mw[1], mw[2], mw[3] || ''].join('').replace(/[^A-Z0-9]/gi, '').toUpperCase();
        if (code.length >= 6) return code;
      }
    }

    const tokens = t.match(/[A-Za-z0-9][A-Za-z0-9./-]{3,24}/g) || [];
    const candidates = [];
    for (const tok of tokens) {
      const norm = tok.toUpperCase().replace(/[^A-Z0-9]/g, '');
      if (norm.length < 5 || STOP_TOKENS.has(norm)) continue;
      if (!(/[A-Z]/.test(norm) && /\d/.test(norm))) continue;
      if (/^\d+(?:KG|CM|MM|DB|RPM|KW|KWH|W|L|ML|BAR|V|HZ|MIN|PA|AW|TER|PPM|DPI|MB|GB|STR)$/.test(norm)) continue;
      if (/^(?:SERIE|SERIES|CLASS|OSZTALY|MODEL|GEN|TYPE|VER)\d+$/.test(norm)) continue;
      const digits = (norm.match(/\d/g) || []).length;
      const letters = (norm.match(/[A-Z]/g) || []).length;
      const score = norm.length + (digits >= 2 ? 3 : 0) + (letters >= 2 ? 2 : 0);
      candidates.push([score, tok.toUpperCase().replace(/^[.\-/]+|[.\-/]+$/g, '')]);
    }
    if (candidates.length) {
      candidates.sort((a, b) => b[0] - a[0]);
      return candidates[0][1];
    }
    return '';
  }

  function parseWarrantyYears(rawWarranty, promoText) {
    if (typeof rawWarranty === 'number' && isFinite(rawWarranty) && rawWarranty > 0) {
      let yrs = Math.round(rawWarranty);
      if (yrs >= 12) yrs = Math.max(1, Math.round(yrs / 12));
      if (yrs >= 1 && yrs <= 15) return { years: yrs, isEu: false };
    }
    const combined = `${rawWarranty || ''} ${promoText || ''}`.trim().toLowerCase();
    if (!combined) return { years: null, isEu: false };
    const isEu = /(?:eu\b|gyártói|gyartoi|výrobc|vyrobc|manufacturer|márkaszerviz)/i.test(combined);

    const mPlus = combined.match(/(\d)\s*\+\s*(\d)\s*(?:év|ev|rok|rokov|let|year)/i);
    if (mPlus) {
      const yrs = parseInt(mPlus[1], 10) + parseInt(mPlus[2], 10);
      if (yrs >= 1 && yrs <= 15) return { years: yrs, isEu: true };
    }
    const mYr = combined.match(/\b(\d{1,2})\s*(?:év|ev|éves|eves|rok|roky|rokov|let|year|years)\b/i);
    if (mYr) {
      const yrs = parseInt(mYr[1], 10);
      if (yrs >= 1 && yrs <= 15) return { years: yrs, isEu };
    }
    const mMo = combined.match(/\b(\d{2,3})\s*(?:hó|ho|hónap|honap|mes|mesiac|mesiacov|měsíc|month)\b/i);
    if (mMo) {
      const mo = parseInt(mMo[1], 10);
      if (mo >= 12 && mo <= 180) return { years: Math.max(1, Math.round(mo / 12)), isEu };
    }
    return { years: null, isEu: false };
  }

  function buildMatchKeys(brand, category, model, ean) {
    const canonEan = normalizeEan(ean);
    const normalizedModel = normalizeModel(model, brand);
    const bLow = String(brand || '').trim().toLowerCase();
    const cLow = String(category || '').trim().toLowerCase();
    return {
      ean: canonEan,
      normalizedModel,
      modelKey: bLow && normalizedModel.length >= 4 ? `${bLow}::${cLow}::${normalizedModel}` : '',
      brandModelKey: bLow && normalizedModel.length >= 5 ? `${bLow}::${normalizedModel}` : ''
    };
  }

  function findMatchingProduct(products, candidate, storeMap, fxRate) {
    const brand = detectBrand(candidate.name || '', candidate.brand || '');
    const category = detectCategory(candidate.name || '', candidate.category || '');
    const model = extractModelCode(candidate.name || '', brand, candidate.model || candidate.sku || '');
    const keys = buildMatchKeys(brand, category, model, candidate.ean || candidate.gtin || '');

    // 1. Primary match: EAN / GTIN
    if (keys.ean) {
      for (const p of products) {
        if (p.ean && normalizeEan(p.ean) === keys.ean) {
          return { product: p, matchType: 'ean', keys, brand, category, model };
        }
      }
    }

    // 2. Secondary match: normalized manufacturer model code (prefer same category, fallback same brand+model with price sanity)
    if (keys.normalizedModel && keys.normalizedModel.length >= 4 && brand) {
      const bLow = brand.toLowerCase();
      let crossCatCandidate = null;
      for (const p of products) {
        if ((p.b || '').toLowerCase() !== bLow) continue;
        const pNorm = p.nm || normalizeModel(p.m, p.b);
        if (pNorm !== keys.normalizedModel) continue;

        // Price sanity guard when storeMap/fxRate available
        if (storeMap && fxRate && candidate.offer && p.o && p.o.length) {
          const stNew = storeMap[candidate.offer.s];
          const newHuf = stNew && stNew.currency === 'EUR' ? candidate.offer.p * fxRate : candidate.offer.p;
          const existingHufs = p.o
            .map(o => {
              const st = storeMap[o.s];
              if (!st) return null;
              return st.currency === 'EUR' ? o.p * fxRate : o.p;
            })
            .filter(v => v && v > 0)
            .sort((a, b) => a - b);
          if (existingHufs.length) {
            const med = existingHufs[Math.floor(existingHufs.length / 2)];
            const ratio = newHuf / med;
            if (ratio < 0.45 || ratio > 2.2) continue;
          }
        }

        if (p.c === category) {
          return { product: p, matchType: 'model', keys, brand, category, model };
        }
        if (!crossCatCandidate) crossCatCandidate = p;
      }
      if (crossCatCandidate) {
        return { product: crossCatCandidate, matchType: 'model', keys, brand, category, model };
      }
    }

    return { product: null, matchType: 'none', keys, brand, category, model };
  }

  function mergeOfferIntoCatalog(products, candidate, storeMap, fxRate, catLabelMap) {
    const res = findMatchingProduct(products, candidate, storeMap, fxRate);
    const offer = candidate.offer;

    if (res.product) {
      const p = res.product;
      if (res.keys.ean && !p.ean) p.ean = res.keys.ean;
      if (res.keys.normalizedModel && !p.nm) p.nm = res.keys.normalizedModel;
      if (candidate.image && !p.im) p.im = candidate.image;
      if (candidate.energy && !p.e) p.e = candidate.energy;

      const idx = p.o.findIndex(o => o.s === offer.s);
      if (idx >= 0) {
        p.o[idx] = { ...p.o[idx], ...offer };
      } else {
        p.o.push(offer);
      }

      const catLbl = (catLabelMap && catLabelMap[p.c]) || p.c;
      p._q = `${p.b} ${p.m} ${p.nm || ''} ${p.ean || ''} ${p.n} ${catLbl} ${(p.sp || []).join(' ')}`.toLowerCase();
      return { action: res.matchType === 'ean' ? 'merged_ean' : 'merged_model', product: p };
    }

    const brand = res.brand || (candidate.name || '').split(/\s+/)[0] || 'Ismeretlen';
    const model = res.model || (candidate.name || '').split(/\s+/)[1] || 'FEED';
    const cat = res.category || 'mosogep';
    const catLbl = (catLabelMap && catLabelMap[cat]) || cat;
    const newProd = {
      id: candidate.id || `xml-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      b: brand,
      m: model,
      nm: res.keys.normalizedModel || normalizeModel(model, brand),
      n: candidate.name || `${brand} ${model}`,
      c: cat,
      e: candidate.energy || '',
      im: candidate.image || '',
      sp: candidate.specs || ['XML'],
      r: null,
      rc: 0,
      o: [offer]
    };
    if (res.keys.ean) newProd.ean = res.keys.ean;
    newProd._q = `${newProd.b} ${newProd.m} ${newProd.nm} ${newProd.ean || ''} ${newProd.n} ${catLbl} ${newProd.sp.join(' ')}`.toLowerCase();
    products.unshift(newProd);
    return { action: 'added', product: newProd };
  }

  return {
    isValidGtinChecksum,
    normalizeEan,
    detectBrand,
    detectCategory,
    normalizeModel,
    extractModelCode,
    parseWarrantyYears,
    buildMatchKeys,
    findMatchingProduct,
    mergeOfferIntoCatalog
  };
});
