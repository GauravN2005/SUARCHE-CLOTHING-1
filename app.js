/**
 * DB-driven frontend controller for School Uniform & Stationery Billing.
 * Products are loaded from uniform_prices via backend API.
 */

// Dynamic API Base URL - supports development, LAN and production
const getAPIBase = () => {
    if (window.APP_CONFIG && window.APP_CONFIG.API_BASE) {
        return window.APP_CONFIG.API_BASE;
    }

    const host = window.location.hostname || '';
    const protocol = window.location.protocol || 'http:';

    // Treat common local hostnames and private LAN IP ranges as development
    const isLocalHostname = host === 'localhost' || host === '0.0.0.0' || host === '127.0.0.1';
    const isLanIp = /^10\.|^192\.168\.|^172\.(1[6-9]|2[0-9]|3[0-1])\./.test(host) || /^\d+\.\d+\.\d+\.\d+$/.test(host);

    if (isLocalHostname || isLanIp) {
        return `${protocol}//${host}:5000`;
    }

    // In production, fall back to the frontend's Vercel API proxy.
    return '/api/proxy';
};

const API_BASE = getAPIBase();
console.log('app.js: Initialized with API_BASE:', API_BASE);
console.log('app.js: XLSX library available:', typeof XLSX !== 'undefined');

// Interceptor to automatically add JWT authorization & security headers to all API calls
(function() {
    const originalFetch = window.fetch;
    window.fetch = function(url, options = {}) {
        options.headers = options.headers || {};
        const token = localStorage.getItem('sut_token') || (state && state.user && state.user.token);
        if (token) {
            if (options.headers instanceof Headers) {
                options.headers.set('Authorization', 'Bearer ' + token);
            } else {
                options.headers['Authorization'] = 'Bearer ' + token;
            }
        }
        if (state && state.user) {
            if (options.headers instanceof Headers) {
                options.headers.set('X-User-Role', state.user.role || '');
                options.headers.set('X-User-School-Id', state.user.school_id || '');
                options.headers.set('X-User-Id', state.user.id || '');
            } else {
                options.headers['X-User-Role'] = state.user.role || '';
                options.headers['X-User-School-Id'] = state.user.school_id || '';
                options.headers['X-User-Id'] = state.user.id || '';
            }
        }
        return originalFetch(url, options);
    };
})();

const STORAGE_USER_KEY = 'sut_user';
const STORAGE_SCHOOL_KEY = 'sut_school_id';
const STORAGE_ACTIVE_TAB_KEY = 'sut_active_tab';
const STORAGE_ACTIVE_BILLING_STUDENT_KEY = 'sut_active_billing_student_id';
const STORAGE_INVOICE_ITEMS_CACHE_KEY = 'sut_invoice_items_cache';
function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

const FETCH_CACHE_TTL_MS = 2000;

const state = {
    user: null,
    activeSchool: null,
    activeBillingStudent: null,
    schools: [],
    students: [],
    invoices: [],
    posItems: [],
    cart: {},
    cartTotal: 0,
    billingPriceByItemId: {},
    billingSizeByItemId: {},
    billingShippedQtyByItemId: {},  // Track shipped quantity per item
    billingPendingQtyByItemId: {},  // Track pending quantity per item
    activeUploadedFileId: null,
    selectedStudentIds: new Set(),
    stocks: [],
    shoeStocks: [],
    shoesStudentsCurrentPage: 1,
    activeShoesTab: 'students',
    paymentMode: 'cash',
    lastStudentsFetchedAt: 0,
    lastInvoicesFetchedAt: 0,
    studentsCurrentPage: 1,
    invoicesCurrentPage: 1,
    invoicesTotalPages: 1,
    invoicesTotalCount: 0,
    pendingItems: new Set(),
    draftBillsCurrentPage: 1,
    invoiceStatusFilter: 'all',
    invoiceDateFilter: '',
    returnedInvoiceIds: new Set(JSON.parse(localStorage.getItem('sut_returned_invoices') || '[]')),
    parentsCurrentPage: 1,
    stocksCurrentPage: 1,
};

let isInvoiceSubmitting = false;
let pendingStudentFocusId = null;
const STUDENTS_PER_PAGE = 12;
const INVOICES_PER_PAGE = 12;
const PARENTS_PER_PAGE = 12;
const STOCKS_PER_PAGE = 12;
const DRAFT_BILLS_PER_PAGE = 12;

const ITEM_ICON_BY_DB_FIELD = {
    shirt: 'img/shirt.png',
    shirts: 'img/shirt.png',
    pant: 'ph-pants',
    skirt: 'ph-dress',
    pina: 'ph-dress',
    t_shirt: 'ph-t-shirt',
    track_pant: 'ph-pants',
    blazer: 'ph-coat-hanger',
    sports_uniform: 'ph-t-shirt',
    belt: 'ph-arrows-in-line-horizontal',
    house_shoes: 'ph-sneaker',
    school_shoes: 'ph-boot',
    socks_house: 'ph-footprints',
    tie: 'img/tie-icon.svg',
    hair_band: 'ph-bandaids',
    school_bag: 'img/school_bag.png',
    pt_suit: 'ph-t-shirt',
    hair_band: 'ph-bandaids',
    hair_belt: 'ph-bandaids',
    pt_socks: 'ph-footprints',
    sweater: 'img/sweater.png',
    bow_2nos: 'img/bow_2nos.png',
};

function showLoadingOverlay(message = 'Generating invoice, please wait...', submessage = 'This may take a few seconds') {
    const overlay = document.getElementById('loading-overlay');
    if (overlay) {
        const titleDiv = overlay.querySelector('div[style*="font-size: 1.15rem"]');
        const descDiv = overlay.querySelector('div[style*="font-size: 0.85rem"]');
        if (titleDiv) titleDiv.textContent = message;
        if (descDiv) descDiv.textContent = submessage;
        overlay.classList.remove('hidden');
    }
}

function hideLoadingOverlay() {
    document.getElementById('loading-overlay')?.classList.add('hidden');
}


// Item name to image mapping
const ITEM_IMAGE_MAP = {
    shirt: 'img/shirt.png',
    'girl shirt': 'img/shirt.png',
    'boy shirt': 'img/shirt.png',
    'boy pant': 'img/Pant.png',
    'pina': 'img/pina.png',
    'skirt': 'img/skirt.png',
    'blazer': 'img/blazer.png',
    'tie': 'img/Tie.png',
    'belt': 'img/Belt.png',
    'socks': 'img/socks.png',
    'pt suit': 'img/pt_suit.png',
    'pant': 'img/Pant.png',
    'pt_suit': 'img/pt_suit.png',
    'hair band': 'img/hair band.png',
    'rubber band': 'img/hair band.png',
    'hair belt': 'img/hair belt.png',
    'pt socks': 'img/socks.png',
    'school uniform': 'img/School_Uniform.png',
    'school_uniform': 'img/School_Uniform.png',
    't-shirt': 'img/T-Shirt.png',
    'half pant': 'img/Half Pant.png',
    'sweater': 'img/sweater.png',
    'school bag': 'img/school_bag.png',
    'school_bag': 'img/school_bag.png',
    'bag': 'img/school_bag.png',
    'bow 2nos': 'img/bow_2nos.png',
    'bow': 'img/bow_2nos.png',
    'bow_2nos': 'img/bow_2nos.png',
};

// Preferred display order for POS item grid
const BOYS_ITEM_ORDER = [
    'shirt',
    'pant',
    'half pant',
    't-shirt',
    'pt suit',
    'tie',
    'belt',
    'socks',
    'pt socks'
];

const GIRLS_ITEM_ORDER = [
    'shirt',
    'pina',
    'skirt',
    't-shirt',
    'pt suit',
    'tie',
    'belt',
    'socks',
    'pt socks',
    'hair belt',
    'hair band'
];

function getPosItemSortIndex(item, genderToken) {
    const name = String(item?.name || '').toLowerCase().trim();
    let order = BOYS_ITEM_ORDER;
    if (genderToken === 'girls') order = GIRLS_ITEM_ORDER;

    for (let i = 0; i < order.length; i++) {
        const keyword = order[i];
        if (name.includes(keyword) || keyword.includes(name)) return i;
    }
    return order.length;
}

function sortPosItems(items, genderToken = '') {
    return [...items].sort((a, b) => getPosItemSortIndex(a, genderToken) - getPosItemSortIndex(b, genderToken));
}

// Cache removed - all data now fetched from database only

function normalizeItemKey(value) {
    return String(value || '').toLowerCase().replace(/[^a-z0-9]/g, '');
}

function getGenderToken(value) {
    const token = String(value || '').trim().toLowerCase();
    if (!token) return '';
    if (token.startsWith('m') || token.includes('male') || token.includes('boy')) return 'boys';
    if (token.startsWith('f') || token.includes('female') || token.includes('girl')) return 'girls';
    return '';
}

function parseStandardNumber(value) {
    if (value === null || value === undefined) return NaN;
    const text = String(value).trim().toLowerCase();
    if (!text) return NaN;
    if (text === 'nursery' || text === 'lkg' || text === 'ukg') return 0;
    // Try to extract a numeric standard (e.g., 'Std 5', '5', '5th')
    const m = text.match(/(\d+)/);
    if (m) return Number(m[1]);
    // Fallback: common words for numbers (one..ten)
    const words = text.toLowerCase();
    const map = { 'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10 };
    for (const k of Object.keys(map)) {
        if (words.includes(k)) return map[k];
    }
    return NaN;
}

function isBoyShirtItem(item) {
    const name = normalizeItemKey(item?.name || item?.item_name || '');
    return name.includes('boy') && name.includes('shirt');
}

function isGirlShirtItem(item) {
    const name = normalizeItemKey(item?.name || item?.item_name || '');
    return name.includes('girl') && name.includes('shirt');
}

function isPantItem(item) {
    const name = normalizeItemKey(item?.name || item?.item_name || '');
    return name.includes('pant') || name.includes('pants');
}

function isPinaItem(item) {
    const name = normalizeItemKey(item?.name || item?.item_name || '');
    return name.includes('pina') || name.includes('pinafore');
}

function isHairBandItem(item) {
    const name = normalizeItemKey(item?.name || item?.item_name || '');
    return name.includes('hair') && name.includes('band') || name.includes('rubberband') || name.includes('hairband');
}

function isHairBeltItem(item) {
    const name = normalizeItemKey(item?.name || item?.item_name || '');
    return name.includes('hair') && name.includes('belt') || name.includes('hairbelt');
}

function formatUserLabel(userLabel) {
    if (!userLabel || userLabel === '-' || String(userLabel).trim() === '') {
        return 'Staff';
    }
    
    let label = String(userLabel).trim();
    
    // Replace underscores or hyphens with spaces
    label = label.replace(/[_-]+/g, ' ');
    
    // Title case capitalize each word (e.g. "admin_user" -> "Admin User")
    label = label.split(' ')
                 .map(word => word.charAt(0).toUpperCase() + word.slice(1))
                 .join(' ');
                 
    return label;
}


function isSkirtItem(item) {
    return normalizeItemKey(item?.name || '').includes('skirt');
}

function getDisplayItemName(item, std) {
    if (!item) return '';
    let rawName = '';
    if (typeof item === 'string') {
        rawName = item.trim();
    } else {
        rawName = String(item.name || item.item_name || item.dress || item.Item || '').trim();
    }
    
    const activeSchoolId = String(state.activeSchool?.id || '').trim();
    if (activeSchoolId === 'd8fe903c-bf21-4fa6-8967-36a886e74dd7') {
        const cleanStd = String(std || state.activeBillingStudent?.std || getSelectedStudentStandard() || '').trim().toLowerCase();
        const numMatch = cleanStd.match(/\d+/);
        const stdNum = numMatch ? parseInt(numMatch[0], 10) : 0;
        
        if (stdNum >= 5 && stdNum <= 10) {
            const normalized = rawName.toLowerCase().replace(/[^a-z0-9]/g, '');
            if (normalized === 'shirt') {
                return 'Full Shirt';
            }
            if (normalized === 'skirt') {
                return 'Divider Skirt';
            }
        }
    }
    
    const normalized = normalizeItemKey(rawName);
    if (normalized === 'boypant' || normalized === 'pant') {
        return 'Pant';
    }
    return rawName;
}

function shouldShowItemForGender(item, genderToken) {
    if (!item) return false;
    
    // Standard-wise item allocation check (Database-driven)
    const activeStdRaw = String(state.activeBillingStudent?.std || getSelectedStudentStandard() || '').trim().toLowerCase();
    if (activeStdRaw) {
        const hasMap = item.standardPriceMap && Object.keys(item.standardPriceMap).length > 0;
        if (hasMap) {
            const hasStd = Object.keys(item.standardPriceMap).some(stdKey => 
                stdKey.trim().toLowerCase() === activeStdRaw
            );
            if (!hasStd) {
                return false;
            }
        }
    }


    if (!genderToken) return true;
    if (isBoyShirtItem(item)) return genderToken === 'boys';
    if (isGirlShirtItem(item)) return genderToken === 'girls';
    try {
        // Use activeBillingStudent.std when available, otherwise fallback to the add-student form value
        const activeStd = parseStandardNumber(state.activeBillingStudent?.std || getSelectedStudentStandard() || 0);
        const isGirlIn8to10 = genderToken === 'girls' && Number.isFinite(activeStd) && activeStd >= 8 && activeStd <= 10;
        if (isSkirtItem(item)) {
            return genderToken === 'girls' && Number.isFinite(activeStd) && activeStd >= 0 && activeStd <= 7;
        }
        if (isPantItem(item)) {
            return genderToken === 'boys' || isGirlIn8to10;
        }
    } catch (err) {
        console.warn('[shouldShowItemForGender] error:', err);
    }

    if (isPinaItem(item)) return genderToken === 'girls';
    if (isHairBandItem(item)) return genderToken === 'girls';
    if (isHairBeltItem(item)) return genderToken === 'girls';
    return true;
}

function pickGenderSpecificShirtItem(items, genderToken) {
    if (!Array.isArray(items) || !items.length) return null;
    if (genderToken === 'boys' || genderToken === 'girls') {
        return items.find(i => normalizeItemKey(i?.name || '') === 'shirt') || items.find(isBoyShirtItem) || items.find(isGirlShirtItem) || null;
    }
    return items.find(i => normalizeItemKey(i?.name || '') === 'shirt') || null;
}

function genId() {
    return Math.random().toString(36).slice(2, 8).toUpperCase();
}

let _toastHideTimer = null;
let _toastClearTimer = null;

function showToast(msg, type = 'success', durationMs = 2500) {
    const toast = document.getElementById('toast');
    const text = document.getElementById('toast-message');
    if (!toast || !text) return;
    if (_toastHideTimer) clearTimeout(_toastHideTimer);
    if (_toastClearTimer) clearTimeout(_toastClearTimer);
    text.textContent = msg;
    toast.style.background = type === 'error' ? 'var(--danger)' : 'var(--bg-card)';
    toast.classList.remove('hidden');
    toast.classList.add('show');

    _toastHideTimer = setTimeout(() => {
        toast.classList.remove('show');
        _toastClearTimer = setTimeout(() => toast.classList.add('hidden'), 300);
    }, durationMs);
}

function showBillingStockAlert(message) {
    const box = document.getElementById('billing-stock-alert');
    const text = document.getElementById('billing-stock-alert-text');
    if (!box || !text) return;
    text.textContent = message;
    box.classList.remove('hidden');
}

function hideBillingStockAlert() {
    const box = document.getElementById('billing-stock-alert');
    if (box) box.classList.add('hidden');
}

function togglePasswordVisibility(inputId, btn) {
    const input = document.getElementById(inputId);
    if (!input || !btn) return;

    const isHidden = input.type === 'password';
    input.type = isHidden ? 'text' : 'password';

    const icon = btn.querySelector('i');
    if (icon) {
        icon.className = `ph ${isHidden ? 'ph-eye-slash' : 'ph-eye'}`;
    }
    btn.setAttribute('aria-label', isHidden ? 'Hide password' : 'Show password');
}

function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove('hidden');
}

function closeModal(id) {
    const el = document.getElementById(id);
    if (el) {
        el.classList.add('hidden');
        if (el.classList.contains('modal-fullscreen')) {
            el.classList.remove('modal-fullscreen');
            document.body.style.overflow = '';
        }
    }
}

function openModalFullscreen(id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.remove('hidden');
    el.classList.add('modal-fullscreen');
    // prevent body scroll while modal open
    document.body.style.overflow = 'hidden';
}

function closeModalFullscreen(id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.remove('modal-fullscreen');
    el.classList.add('hidden');
    document.body.style.overflow = '';
}

function setPaymentMode(mode) {
    if (mode !== 'cash' && mode !== 'online') {
        return; // Invalid mode
    }
    state.paymentMode = mode;

    // Update button active states specifically in the POS billing payment mode section
    const buttons = document.querySelectorAll('.payment-mode-section .payment-mode-btn');
    buttons.forEach(btn => {
        if (btn.dataset.mode === mode) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    // Toggle UTR input visibility
    const utrContainer = document.getElementById('utr-input-container');
    const utrInput = document.getElementById('utr-number-input');
    if (utrContainer) {
        if (mode === 'online') {
            utrContainer.style.display = 'block';
        } else {
            utrContainer.style.display = 'none';
            if (utrInput) utrInput.value = ''; // Clear for cash
        }
    }
}

function showView(viewId, pushToHistory = true) {
    if (viewId === 'view-school-select' && state.user?.role === 'viewer') {
        showToast('Access Denied: You cannot change school.', 'error');
        showView('app-shell', pushToHistory);
        return;
    }

    document.querySelectorAll('.view, #app-shell').forEach(el => el.classList.add('hidden'));
    const target = document.getElementById(viewId);
    if (target) target.classList.remove('hidden');

    if (pushToHistory && viewId !== 'app-shell') {
        history.pushState({
            viewId,
            tabId: state.activeTab || 'dashboard',
            schoolId: state.activeSchool?.id || null
        }, '', `#${viewId}`);
    }

    // Ensure school list is always refreshed when this screen is shown.
    if (viewId === 'view-school-select') {
        fetchSchools().catch(() => {});
    }
}

function showRegisterModal() {
    document.getElementById('register-form')?.reset();
    document.getElementById('register-school-group')?.classList.add('hidden');
    openModal('register-modal');
}

function showChangePasswordModal() {
    if (!state.user?.id && !state.user?.email) {
        showToast('Please login first.', 'error');
        return;
    }

    document.getElementById('change-password-form')?.reset();
    openModal('change-password-modal');
}

function isAdminUser() {
    return String(state.user?.role || '').toLowerCase() === 'admin';
}

function applySchoolSelectionRoleAccess() {
    const addSchoolBtn = document.getElementById('btn-open-add-school');
    if (!addSchoolBtn) return;

    if (isAdminUser()) addSchoolBtn.classList.remove('hidden');
    else addSchoolBtn.classList.add('hidden');
}

function applyViewerAccess() {
    const isViewer = state.user?.role === 'viewer';
    
    // Hide/show Change School button in topbar
    const changeSchoolBtn = document.querySelector('.active-school-badge button');
    if (changeSchoolBtn) {
        if (isViewer) {
            changeSchoolBtn.classList.add('hidden');
        } else {
            changeSchoolBtn.classList.remove('hidden');
        }
    }

    // Hide stocks modification panels
    const stocksUploadPanel = document.querySelector('.stocks-upload-panel');
    const deleteStockBtn = document.querySelector('#subview-stocks .btn-danger');
    if (isViewer) {
        if (stocksUploadPanel) stocksUploadPanel.classList.add('hidden');
        if (deleteStockBtn) deleteStockBtn.classList.add('hidden');
    } else {
        if (stocksUploadPanel) stocksUploadPanel.classList.remove('hidden');
        if (deleteStockBtn) deleteStockBtn.classList.remove('hidden');
    }

    // Hide restricted dashboard cards & floating sidebar items
    const parentsCard = document.querySelector('.action-card[onclick*="switchNav(\'parents\')"]');
    const studentsListCard = document.querySelector('.action-card[onclick*="switchNav(\'students-list\')"]');
    const studentsUploadCard = document.querySelector('.action-card[onclick*="switchNav(\'students-upload\')"]');
    const shoesCard = document.getElementById('card-shoes');
    const navParents = document.getElementById('nav-parents');
    const navStudents = document.getElementById('nav-students');
    const navShoes = document.getElementById('nav-shoes');

    if (isViewer) {
        if (parentsCard) parentsCard.classList.add('hidden');
        if (studentsListCard) studentsListCard.classList.add('hidden');
        if (studentsUploadCard) studentsUploadCard.classList.add('hidden');
        if (shoesCard) shoesCard.classList.add('hidden');
        if (navParents) navParents.classList.add('hidden');
        if (navStudents) navStudents.classList.add('hidden');
        if (navShoes) navShoes.classList.add('hidden');
    } else {
        if (parentsCard) parentsCard.classList.remove('hidden');
        if (studentsListCard) studentsListCard.classList.remove('hidden');
        if (studentsUploadCard) studentsUploadCard.classList.remove('hidden');
        if (navParents) navParents.classList.remove('hidden');
        if (navStudents) navStudents.classList.remove('hidden');
    }
}

function openAddSchoolModal() {
    if (!isAdminUser()) {
        showToast('Only admin can add school.', 'error');
        return;
    }
    openModal('add-school-modal');
}

function updateTopbarUserInfo() {
    const nameEl = document.querySelector('.user-name');
    const roleEl = document.getElementById('active-user-role');
    if (nameEl) {
        nameEl.textContent = state.user?.displayName || state.user?.name || state.user?.username || state.user?.email || 'User';
    }
    if (roleEl) {
        if (state.user?.role === 'admin') {
            roleEl.textContent = 'Admin';
        } else if (state.user?.role === 'viewer') {
            roleEl.textContent = 'Viewer';
        } else {
            roleEl.textContent = 'Worker';
        }
    }
}

function persistUserSession() {
    try {
        if (state.user) localStorage.setItem(STORAGE_USER_KEY, JSON.stringify(state.user));
    } catch (e) {
        console.warn('Unable to persist user session', e);
    }
}

function persistActiveSchoolSession() {
    try {
        const schoolId = state.activeSchool?.id ? String(state.activeSchool.id) : '';
        if (schoolId) localStorage.setItem(STORAGE_SCHOOL_KEY, schoolId);
    } catch (e) {
        console.warn('Unable to persist school session', e);
    }
}

function persistActiveTabSession(tabName) {
    try {
        if (tabName) localStorage.setItem(STORAGE_ACTIVE_TAB_KEY, String(tabName));
    } catch (e) {
        console.warn('Unable to persist active tab', e);
    }
}

function persistActiveBillingStudentSession(studentId) {
    try {
        if (studentId) {
            localStorage.setItem(STORAGE_ACTIVE_BILLING_STUDENT_KEY, String(studentId));
            return;
        }
        localStorage.removeItem(STORAGE_ACTIVE_BILLING_STUDENT_KEY);
    } catch (e) {
        console.warn('Unable to persist billing student', e);
    }
}

function readInvoiceItemsCache() {
    try {
        const raw = localStorage.getItem(STORAGE_INVOICE_ITEMS_CACHE_KEY);
        const parsed = raw ? JSON.parse(raw) : {};
        return parsed && typeof parsed === 'object' ? parsed : {};
    } catch (err) {
        console.warn('Unable to read invoice items cache', err);
        return {};
    }
}

function writeInvoiceItemsCache(cache) {
    try {
        localStorage.setItem(STORAGE_INVOICE_ITEMS_CACHE_KEY, JSON.stringify(cache || {}));
    } catch (err) {
        console.warn('Unable to write invoice items cache', err);
    }
}

function cacheInvoiceItems(invoiceId, items) {
    const key = String(invoiceId || '').trim();
    if (!key) return;
    const cache = readInvoiceItemsCache();
    const nextItems = Array.isArray(items) ? items : [];
    const existingItems = Array.isArray(cache[key]) ? cache[key] : [];

    // Never replace a richer cached invoice with a shorter one-item payload.
    // This prevents draft-bill refreshes from wiping out the full invoice item list.
    if (existingItems.length > nextItems.length) {
        return;
    }

    cache[key] = nextItems;
    writeInvoiceItemsCache(cache);
}

function getCachedInvoiceItems(invoiceId) {
    const key = String(invoiceId || '').trim();
    if (!key) return [];
    const cache = readInvoiceItemsCache();
    return Array.isArray(cache[key]) ? cache[key] : [];
}

function clearPersistedSession() {
    try {
        localStorage.removeItem(STORAGE_USER_KEY);
        localStorage.removeItem(STORAGE_SCHOOL_KEY);
        localStorage.removeItem(STORAGE_ACTIVE_TAB_KEY);
        localStorage.removeItem(STORAGE_ACTIVE_BILLING_STUDENT_KEY);
    } catch (e) {
        console.warn('Unable to clear persisted session', e);
    }
}

function debounce(fn, delay = 160) {
    let timer = null;
    return (...args) => {
        if (timer) window.clearTimeout(timer);
        timer = window.setTimeout(() => fn(...args), delay);
    };
}

function restoreSessionIfAvailable() {
    let user = null;
    let schoolId = '';
    let activeTab = 'dashboard';
    let activeBillingStudentId = '';

    try {
        const rawUser = localStorage.getItem(STORAGE_USER_KEY);
        user = rawUser ? JSON.parse(rawUser) : null;
        schoolId = String(localStorage.getItem(STORAGE_SCHOOL_KEY) || '');
        activeTab = String(localStorage.getItem(STORAGE_ACTIVE_TAB_KEY) || 'dashboard');
        activeBillingStudentId = String(localStorage.getItem(STORAGE_ACTIVE_BILLING_STUDENT_KEY) || '');
    } catch (e) {
        user = null;
        schoolId = '';
        activeTab = 'dashboard';
        activeBillingStudentId = '';
    }

    if (!user) return;

    state.user = user;
    updateTopbarUserInfo();
    fetchSchools().then(() => {
        if (user.role === 'viewer') {
            state.activeSchool = state.schools.find(s => String(s.id) === String(user.school_id)) || null;
        } else if (schoolId) {
            state.activeSchool = state.schools.find(s => String(s.id) === schoolId) || null;
        }

        if (state.activeSchool) {
            document.getElementById('active-school-name').textContent = state.activeSchool.name;
            updateTopbarUserInfo();

            // Apply viewer access or normal access
            if (user.role === 'viewer') {
                applyViewerAccess();
            } else {
                // Show all sections/actions for both admin and worker.
                // Keep shoe stock strictly hidden unless authorized for the active school
                document.querySelectorAll('.admin-only').forEach(el => {
                    if (el.id !== 'card-shoes' && el.id !== 'nav-shoes') {
                        el.classList.remove('hidden');
                    }
                });
                updateShoesSectionVisibility();
                
                // Reset viewer constraints for normal users
                const changeSchoolBtn = document.querySelector('.active-school-badge button');
                if (changeSchoolBtn) changeSchoolBtn.classList.remove('hidden');
                
                const stocksUploadPanel = document.querySelector('.stocks-upload-panel');
                const deleteStockBtn = document.querySelector('#subview-stocks .btn-danger');
                if (stocksUploadPanel) stocksUploadPanel.classList.remove('hidden');
                if (deleteStockBtn) deleteStockBtn.classList.remove('hidden');
                
                const navParents = document.getElementById('nav-parents');
                const navStudents = document.getElementById('nav-students');
                if (navParents) navParents.classList.remove('hidden');
                if (navStudents) navStudents.classList.remove('hidden');
                updateShoesSectionVisibility();
            }

            showView('app-shell');
            loadUniformCatalog().finally(() => {
                Promise.all([fetchStudents({ force: true }), fetchInvoices({ force: true })])
                    .finally(() => {
                        loadStocks();
                        const allowedTabs = user.role === 'viewer'
                            ? new Set(['dashboard', 'billing', 'billing-pos', 'stocks'])
                            : new Set(['dashboard', 'students-list', 'parents', 'billing', 'billing-pos', 'stocks', 'shoes']);
                        const resolvedTab = allowedTabs.has(activeTab) ? activeTab : 'dashboard';

                        if (resolvedTab === 'billing-pos') {
                            state.activeBillingStudent = state.students.find(s => String(s.id || '') === activeBillingStudentId) || null;
                            if (!state.activeBillingStudent) {
                                persistActiveTabSession('billing');
                                switchNav('billing');
                                return;
                            }
                        }

                        switchNav(resolvedTab);
                    });
            });
            return;
        }

        applySchoolSelectionRoleAccess();
        showView('view-school-select');
    }).catch(() => {
        clearPersistedSession();
        state.user = null;
        showView('view-login');
    });
}

// Removed: localStorage cache functions - now loading fresh data from database only
function getUploadedFilesForActiveSchool() {
    // Returns empty - files no longer cached locally
    return [];
}

function getDbFieldForPosItem(item) {
    return item?.dbField || null;
}

function normalizeCatalogItem(item, index) {
    const dbField = item?.db_field || item?.dbField || '';
    const priceMap = (item?.price_map && typeof item.price_map === 'object') ? item.price_map : {};
    const standardPriceMap = (item?.standard_price_map && typeof item.standard_price_map === 'object') ? item.standard_price_map : {};
    const parsedDefault = Number(item?.default_price);
    const itemName = String(item?.item_name || item?.name || '').trim();

    let iconClass = ITEM_ICON_BY_DB_FIELD[dbField] || 'ph-package';

    // Use the exact PNG assets for these items so the product cards match the images in /img.
    if (dbField === 'skirt' || itemName.toLowerCase().includes('skirt')) {
        iconClass = 'img/skirt.png';
    }
    if (dbField === 'blazer' || itemName.toLowerCase().includes('blazer')) {
        iconClass = 'img/blazer.png';
    }

    if (dbField === 'shirt' || itemName.toLowerCase().includes('shirt')) {
        iconClass = 'img/shirt.png';
    }
    if (itemName.toLowerCase() === 'boy pant') {
        iconClass = 'img/Pant.png';
    }
    // Pina gets skirt icon
    if (itemName.toLowerCase().includes('pina')) {
        iconClass = 'ph-skirt';
    }
    // PT Suit gets hoodie icon
    if (itemName.toLowerCase().includes('pt suit')) {
        iconClass = 'ph-hoodie';
    }

    return {
        id: index + 1,
        name: itemName,
        dbField,
        img: iconClass,
        sizes: Array.isArray(item?.sizes) ? item.sizes.filter(Boolean) : [],
        priceMap,
        standardPriceMap,
        defaultPrice: Number.isFinite(parsedDefault) ? parsedDefault : 0,
    };
}

function renderProductIconMarkup(item) {
    const itemName = String(item?.name || '').trim().toLowerCase();
    const itemDbField = String(item?.dbField || item?.db_field || '').trim().toLowerCase();

    // If active school + student is Pune and a girl in 8-10, show pant icon for skirt
    const PUNE_SCHOOL_ID = 'e381a12e-ab05-426a-adc1-016369954b11';
    const activeSchoolId = String(state.activeSchool?.id || '').trim();
    const activeStd = parseStandardNumber(state.activeBillingStudent?.std || state.activeBillingStudent?.std || 0);
    const genderRaw = String(state.activeBillingStudent?.gender || '').toLowerCase();
    const isGirlIn8to10Pune = activeSchoolId === PUNE_SCHOOL_ID && Number.isFinite(activeStd) && activeStd >= 8 && activeStd <= 10 && genderRaw.includes('f');
    // Global check: any girl in standards 8-10 (regardless of school)
    const isGirlIn8to10Global = Number.isFinite(activeStd) && activeStd >= 8 && activeStd <= 10 && genderRaw.includes('f');

    if (itemName === 'blazer' || itemDbField === 'blazer') {
        return `<img class="product-image-icon" src="/img/blazer.png" alt="Blazer icon">`;
    }
    if (itemName.includes('skirt') || itemDbField === 'skirt') {
        if (isGirlIn8to10Pune || isGirlIn8to10Global) {
            return `<img class="product-image-icon" src="/img/Pant.png" alt="Pant icon">`;
        }
        return `<img class="product-image-icon" src="/img/skirt.png" alt="Skirt icon">`;
    }

    // If this is a pant item and we're in the girl 8-10 case, show the boy pant image so girls see the same pant icon
    if ((itemName === 'pant' || itemDbField === 'pant') && (isGirlIn8to10Pune || isGirlIn8to10Global)) {
        return `<img class="product-image-icon" src="/img/Pant.png" alt="Pant icon">`;
    }

    // First priority: Check ITEM_IMAGE_MAP for exact name match
    const mappedImage = ITEM_IMAGE_MAP[itemName];
    if (mappedImage) {
        return `<img class="product-image-icon" src="/${mappedImage.replace(/^\/+/, '')}" alt="${String(item?.name || 'Product')} icon">`;
    }

    // Second priority: Check if item has an img field
    const iconValue = String(item?.img || '').trim();
    const lower = iconValue.toLowerCase();
    const isImage = lower.endsWith('.svg') || lower.endsWith('.png') || lower.endsWith('.jpg') || lower.endsWith('.jpeg') || lower.endsWith('.webp');
    if (isImage) {
        return `<img class="product-image-icon" src="${iconValue}" alt="${String(item?.name || 'Product')} icon">`;
    }

    // Fallback to icon
    return `<i class="ph ${iconValue || 'ph-package'}"></i>`;
}

function parseUniformCellValue(rawValue) {
    if (rawValue === null || rawValue === undefined || String(rawValue).trim() === '') {
        return { qty: 0, size: '' };
    }

    const text = String(rawValue).trim();
    const token = text.toLowerCase();
    if (token === '-' || token === '--' || token === 'na' || token === 'n/a' || token === 'none') {
        return { qty: 0, size: '' };
    }

    const numberValue = Number(text);
    if (!Number.isNaN(numberValue)) {
        if (numberValue <= 0) return { qty: 0, size: '' };
        if (numberValue <= 10) return { qty: Math.round(numberValue), size: '' };
        return { qty: 1, size: text };
    }

    return { qty: 1, size: text };
}

function getBillingUnitPrice(itemId) {
    const parsed = Number(state.billingPriceByItemId[itemId]);
    return Number.isFinite(parsed) ? parsed : 0;
}

function resolveCatalogUnitPrice(item, standardToken, genderToken, selectedSize = '') {
    if (!item) return 0;

    const pickPrice = (entry) => {
        if (!entry || typeof entry !== 'object') return 0;
        const orderedCandidates = [
            genderToken ? entry[genderToken] : null,
            entry.default,
            entry[''],
            entry.boys,
            entry.girls,
        ];
        for (const candidate of orderedCandidates) {
            const parsed = Number(candidate);
            if (Number.isFinite(parsed) && parsed > 0) return parsed;
        }
        return 0;
    };

    const pickFromSizeMap = (mapObj) => {
        if (!mapObj || typeof mapObj !== 'object') return 0;
        const sizeNorm = String(selectedSize || '').trim().toLowerCase();
        if (sizeNorm) {
            const exactKey = Object.keys(mapObj).find(k => k.trim().toLowerCase() === sizeNorm);
            if (exactKey) {
                const p = pickPrice(mapObj[exactKey]);
                if (p > 0) return p;
            }
        }
        for (const sizeKey of Object.keys(mapObj)) {
            const p = pickPrice(mapObj[sizeKey]);
            if (p > 0) return p;
        }
        return 0;
    };

    const stdKey = String(standardToken || '').trim().toLowerCase();
    let stdMap = null;
    if (stdKey && item.standardPriceMap && typeof item.standardPriceMap === 'object') {
        const matchedKey = Object.keys(item.standardPriceMap).find(k => k.toLowerCase() === stdKey);
        if (matchedKey) stdMap = item.standardPriceMap[matchedKey];
    }
    const stdPrice = pickFromSizeMap(stdMap);
    if (stdPrice > 0) return stdPrice;

    const mapPrice = pickFromSizeMap(item.priceMap);
    if (mapPrice > 0) return mapPrice;

    return Number.isFinite(item.defaultPrice) ? item.defaultPrice : 0;
}

function getBillingStudentUnitPrice(item, size) {
    if (!item) return 0;

    const stdToken = String(state.activeBillingStudent?.std || '').trim();
    const genderRaw = String(state.activeBillingStudent?.gender || '').trim().toLowerCase();
    const genderToken = (genderRaw === 'male' || genderRaw === 'boy' || genderRaw === 'boys')
        ? 'boys'
        : ((genderRaw === 'female' || genderRaw === 'girl' || genderRaw === 'girls') ? 'girls' : '');

    return resolveCatalogUnitPrice(item, stdToken, genderToken, size);
}

// REMOVED: buildInvoiceQuantitiesPayload - no longer needed (database-only approach)

function loadUniformCatalog() {
    if (!state.activeSchool?.id) return Promise.resolve();

    // Clear stale items immediately so another school's catalog cannot remain visible
    // while the new school's catalog is loading.
    state.posItems = [];

    return fetch(`${API_BASE}/uniform-catalog/${state.activeSchool.id}`)
        .then(res => res.json())
        .then(data => {
            const items = Array.isArray(data?.items) ? data.items : [];
            state.posItems = items.map((item, index) => normalizeCatalogItem(item, index)).filter(item => item.name);
            if (!state.posItems.length) {
                showToast('No products found in uniform_prices for selected school.', 'error');
            }
        })
        .catch(err => {
            console.error('loadUniformCatalog error', err);
            state.posItems = [];
            showToast('Failed to load products from database', 'error');
        });
}

function fetchSchools() {
    return fetch(`${API_BASE}/schools`)
        .then(res => res.json())
        .then(data => {
            const rows = Array.isArray(data)
                ? data
                : Array.isArray(data?.data)
                    ? data.data
                    : Array.isArray(data?.schools)
                        ? data.schools
                        : [];
            
            state.schools = rows
                .map((row, idx) => {
                    const id = row?.id ? String(row.id) : '';
                    const schoolName = String(
                        row?.school_name || row?.name || row?.school || row?.schoolName || ''
                    ).trim();

                    return {
                        id,
                        name: schoolName || `School ${idx + 1}`,
                        address: row?.address || '',
                        contact_person: row?.contact_person || '',
                        contact_person_number: row?.contact_person_number || '',
                        academic_year: row?.academic_year || '',
                    };
                })
                .filter(s => s.id);
            populateSchoolDropdown();
        })
        .catch(err => {
            console.error('fetchSchools error', err);
            state.schools = [];
            populateSchoolDropdown();
            showToast('Failed to load schools from server.', 'error');
        });
}

function populateSchoolDropdown() {
    const select = document.getElementById('school-dropdown');
    if (!select) return;
    select.innerHTML = '';

    if (!state.schools.length) {
        const placeholder = document.createElement('option');
        placeholder.value = '';
        placeholder.textContent = 'No schools found. Add a school first.';
        placeholder.selected = true;
        select.appendChild(placeholder);
        return;
    }

    const placeholder = document.createElement('option');
    placeholder.value = '';
    placeholder.textContent = 'Select a school';
    placeholder.selected = true;
    placeholder.disabled = true;
    select.appendChild(placeholder);

    state.schools.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.id;
        opt.textContent = s.name || s.id;
        select.appendChild(opt);
    });
}

function fetchStudents(options = {}) {
    const force = Boolean(options.force);
    if (!state.activeSchool?.id) return Promise.resolve();

    if (!force && state.students.length && (Date.now() - state.lastStudentsFetchedAt) < FETCH_CACHE_TTL_MS) {
        renderStudentsTable(document.getElementById('search-student')?.value || '');
        renderParentsTable();
        return Promise.resolve();
    }

    return fetch(`${API_BASE}/students/school/${state.activeSchool.id}`)
        .then(res => res.json())
        .then(data => {
            const rows = Array.isArray(data) ? data : [];
            state.students = rows.map((student, idx) => ({
                id: student.id,
                sNo: student.sr_no || String(idx + 1),
                std: student.std || '',
                name: student.student_name || '',
                phone: student.mobile_no || '',
                parent: student.parent_name || '',
                gender: student.gender || '',
                house: student.house || '',
                address: student.address || '',
                school_id: student.school_id,
                uniform_data: student,
            }));
            state.lastStudentsFetchedAt = Date.now();

            renderStudentsTable(document.getElementById('search-student')?.value || '');
            renderParentsTable();
            renderDashboardOverview();
            fetchDashboardAnalytics();
        })
        .catch(err => {
            console.error('fetchStudents error', err);
            showToast('Failed to load students', 'error');
        });
}

function fetchDashboardAnalytics() {
    if (!state.activeSchool?.id) return Promise.resolve();
    return fetch(`${API_BASE}/invoices/school/${encodeURIComponent(state.activeSchool.id)}/analytics`)
        .then(res => (res.ok ? res.json() : null))
        .then(data => {
            if (data?.success) {
                state.analytics = data;
                renderDashboardOverview();
            }
        })
        .catch(() => {});
}

function fetchInvoices(options = {}) {
    const force = Boolean(options.force);
    const targetPage = options.page ? Math.max(1, Number(options.page)) : (state.invoicesCurrentPage || 1);
    if (!state.activeSchool?.id) {
        state.invoices = [];
        state.invoicesCurrentPage = 1;
        state.invoicesTotalPages = 1;
        state.invoicesTotalCount = 0;
        state.draftBillsCurrentPage = 1;
        renderInvoicesTable();
        return Promise.resolve();
    }

    if (!force && !options.page && state.invoices.length && (Date.now() - state.lastInvoicesFetchedAt) < FETCH_CACHE_TTL_MS) {
        renderInvoicesTable();
        renderBillingStudentsTable(document.getElementById('search-billing-student')?.value || '');
        return Promise.resolve();
    }

    const statusParam = encodeURIComponent(state.invoiceStatusFilter || 'all');
    const searchParam = encodeURIComponent(String(document.getElementById('search-billing-student')?.value || '').trim());
    const dateParam = encodeURIComponent(String(state.invoiceDateFilter || '').trim());
    const url = `${API_BASE}/invoices/school/${state.activeSchool.id}?page=${targetPage}&limit=${INVOICES_PER_PAGE}&status=${statusParam}&search=${searchParam}&date_to=${dateParam}`;

    return fetch(url)
        .then(res => {
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            return res.json();
        })
        .then(data => {
            state.invoices = Array.isArray(data?.data) ? data.data.map(inv => ({
                ...inv,
                items: Array.isArray(inv?.items) ? inv.items : getCachedInvoiceItems(inv?.id),
            })) : [];
            state.invoicesCurrentPage = Number(data?.page || targetPage) || 1;
            state.invoicesTotalPages = Number(data?.total_pages || 1) || 1;
            state.invoicesTotalCount = Number(data?.total ?? state.invoices.length) || 0;
            state.draftBillsCurrentPage = 1;
            state.lastInvoicesFetchedAt = Date.now();
            renderInvoicesTable();
            renderBillingStudentsTable(document.getElementById('search-billing-student')?.value || '');
            renderDashboardOverview();
            fetchDashboardAnalytics();
        })
        .catch(err => {
            console.error('fetchInvoices error', err);
            showToast('Server/Database unavailable. Showing last loaded bills — please retry.', 'error');
            renderInvoicesTable();
            renderBillingStudentsTable(document.getElementById('search-billing-student')?.value || '');
        });
}

    function getInvoiceStatusToken(invoice) {
        return String(invoice?.status || '').trim().toLowerCase();
    }

    function invoiceHasPendingItems(invoice) {
        const items = Array.isArray(invoice?.items) ? invoice.items : getCachedInvoiceItems(invoice?.id);
        return items.some(item => {
            const raw = item?.is_pending;
            const inferredPending = raw === true || raw === 1 || String(raw) === '1' || String(raw).toLowerCase() === 'true';
            const explicitPending = Number(item?.quantity_pending || 0) > 0;
            return inferredPending || explicitPending;
        });
    }

function switchNav(target, pushToHistory = true) {
    // Consolidate legacy routes into Students (with inline Excel upload) and Billing (with Draft filter)
    if (target === 'students-upload') {
        switchNav('students-list', pushToHistory);
        toggleStudentExcelUpload(true);
        return;
    }
    if (target === 'draft-bills' || target === 'invoices') {
        setInvoiceStatusFilter('draft');
        switchNav('billing', pushToHistory);
        return;
    }

    if (state.user?.role === 'viewer') {
        const allowedTabsForViewer = new Set(['dashboard', 'billing', 'billing-pos', 'stocks']);
        if (!allowedTabsForViewer.has(target)) {
            showToast('Access Denied: You do not have access to this section', 'error');
            if (target !== 'dashboard') {
                switchNav('dashboard', pushToHistory);
            }
            return;
        }
    }

    persistActiveTabSession(target);
    document.querySelectorAll('.subview').forEach(el => el.classList.add('hidden'));
    const current = document.getElementById(`subview-${target}`);
    if (current) current.classList.remove('hidden');

    document.querySelectorAll('.sidebar-nav .nav-item').forEach(el => {
        if (el.getAttribute('data-target') === target) el.classList.add('active');
        else el.classList.remove('active');
    });

    if (pushToHistory) {
        history.pushState({
            viewId: 'app-shell',
            tabId: target,
            schoolId: state.activeSchool?.id || null
        }, '', `#tab-${target}`);
    }

    if (target === 'dashboard') {
        updateShoesSectionVisibility();
        renderDashboardOverview();
    }
    if (target === 'students-list') renderStudentsTable(document.getElementById('search-student')?.value || '');
    if (target === 'parents') {
        state.parentsCurrentPage = 1;
        fetchStudents().finally(() => renderParentsTable());
    }
    if (target === 'stocks') loadStocks();
    if (target === 'shoes') {
        loadShoeStocks();
        fetchStudents().finally(() => {
            renderShoesStudentsTable(document.getElementById('search-shoes-student')?.value || '', true);
        });
        loadShoeInvoices();
        switchShoesTab(state.activeShoesTab || 'students');
    }
    if (target === 'billing') {
        const dateEl = document.getElementById('export-sale-date-input');
        if (dateEl && !dateEl.value) {
            const now = new Date();
            dateEl.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
        }
        Promise.all([fetchStudents(), fetchInvoices()])
            .finally(() => {
                renderBillingStudentsTable(document.getElementById('search-billing-student')?.value || '');
                if (state.invoiceStatusFilter === 'draft') {
                    const draftSec = document.getElementById('billing-draft-pending-section');
                    if (draftSec) draftSec.classList.remove('hidden');
                    renderDraftBillsWithPendingItems();
                }
            });
    }
    if (target === 'billing-pos') {
        if (!state.activeBillingStudent) {
            showToast('Select a student first from Students list.', 'error');
            switchNav('students-list', pushToHistory);
            return;
        }
        setupBillingView();
    }
}

function toggleSidebar(forceCollapsed) {
    const sb = document.getElementById('floating-sidebar');
    if (!sb) return;
    const next = typeof forceCollapsed === 'boolean' ? forceCollapsed : !sb.classList.contains('collapsed');
    sb.classList.toggle('collapsed', next);
    try {
        localStorage.setItem('sut_sidebar_collapsed', next ? '1' : '0');
    } catch (e) {}
}

function toggleStudentExcelUpload(forceState) {
    const panel = document.getElementById('inline-student-upload-panel');
    if (!panel) return;
    if (typeof forceState === 'boolean') {
        panel.classList.toggle('hidden', !forceState);
    } else {
        panel.classList.toggle('hidden');
    }
}

function renderDashboardOverview() {
    const kpiStocksEl = document.getElementById('kpi-total-stocks');
    const kpiStocksSubEl = document.getElementById('kpi-total-stocks-sub');
    const kpiStudentsEl = document.getElementById('kpi-total-students');
    const kpiTodayRevEl = document.getElementById('kpi-today-revenue');
    const kpiTodayBillsSubEl = document.getElementById('kpi-today-bills-sub');
    const kpiOverallRevEl = document.getElementById('kpi-overall-revenue');
    const kpiOverallBillsSubEl = document.getElementById('kpi-overall-bills-sub');
    const chartEl = document.getElementById('dashboard-std-chart');
    const chartTotalBadge = document.getElementById('dashboard-chart-total-bills');
    const activityEl = document.getElementById('dashboard-recent-activities');

    if (!kpiStocksEl || !kpiStudentsEl || !kpiTodayRevEl || !kpiOverallRevEl) return;

    // 1. Real-time Stocks Sum
    const stockRows = Array.isArray(state.stocks) ? state.stocks : [];
    const totalStocks = stockRows.reduce((sum, row) => sum + (Number(row?.stock) || 0), 0);
    kpiStocksEl.textContent = totalStocks.toLocaleString('en-IN');
    if (kpiStocksSubEl) kpiStocksSubEl.textContent = `${stockRows.length} stock rows in inventory`;

    // 2. Real-time Students Count
    const students = Array.isArray(state.students) ? state.students : [];
    kpiStudentsEl.textContent = students.length.toLocaleString('en-IN');

    // 3. Real-time Today & Overall Revenue (uses fast SQL /analytics when available, else local invoices)
    const invoices = Array.isArray(state.invoices) ? state.invoices : [];
    const todayDateStr = new Date().toDateString();
    let todayRevenue = 0;
    let todayPaidCount = 0;
    let overallRevenue = 0;
    let overallPaidCount = 0;

    const studentStdLookup = new Map();
    students.forEach(st => {
        if (st?.id) studentStdLookup.set(String(st.id), String(st.std || st.standard || '').trim());
    });

    const stdStats = new Map();
    if (state.analytics?.kpi) {
        todayRevenue = Number(state.analytics.kpi.today_revenue || 0) || 0;
        todayPaidCount = Number(state.analytics.kpi.today_paid_bills || 0) || 0;
        overallRevenue = Number(state.analytics.kpi.overall_revenue || 0) || 0;
        overallPaidCount = Number(state.analytics.kpi.paid_bills || 0) || 0;
        (state.analytics.by_standard || []).forEach(r => {
            const stdRaw = String(r.std || 'Other').trim() || 'Other';
            stdStats.set(stdRaw, {
                std: stdRaw,
                bills: Number(r.bills || 0) || 0,
                revenue: Number(r.revenue || 0) || 0,
            });
        });
    } else {
        invoices.forEach(inv => {
            const status = String(inv?.status || '').trim().toLowerCase();
            const amount = Number(inv?.total ?? inv?.amount ?? 0) || 0;
            const createdRaw = inv?.created_at || inv?.invoice_date || '';
            const parsedDate = createdRaw ? new Date(createdRaw) : null;
            const isInvToday = parsedDate && !Number.isNaN(parsedDate.getTime()) && parsedDate.toDateString() === todayDateStr;

            if (status === 'paid') {
                overallRevenue += amount;
                overallPaidCount += 1;
                if (isInvToday) {
                    todayRevenue += amount;
                    todayPaidCount += 1;
                }
            }

            const stdRaw = String(inv?.student_std || inv?.std || studentStdLookup.get(String(inv?.student_id || '')) || 'Other').trim() || 'Other';
            if (!stdStats.has(stdRaw)) {
                stdStats.set(stdRaw, { std: stdRaw, bills: 0, revenue: 0 });
            }
            const entry = stdStats.get(stdRaw);
            entry.bills += 1;
            if (status === 'paid') entry.revenue += amount;
        });
    }

    kpiTodayRevEl.textContent = `₹${todayRevenue.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    if (kpiTodayBillsSubEl) kpiTodayBillsSubEl.textContent = `${todayPaidCount} paid bill${todayPaidCount === 1 ? '' : 's'} today`;

    kpiOverallRevEl.textContent = `₹${overallRevenue.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    if (kpiOverallBillsSubEl) kpiOverallBillsSubEl.textContent = `${overallPaidCount} paid bill${overallPaidCount === 1 ? '' : 's'} total`;

    // 4. Standard-wise Bills Donut Chart + Bar Chart
    const pieEl = document.getElementById('dashboard-std-pie');
    if (chartTotalBadge) chartTotalBadge.textContent = `${invoices.length} Bill${invoices.length === 1 ? '' : 's'}`;
    if (chartEl) {
        if (!stdStats.size) {
            if (pieEl) pieEl.innerHTML = '';
            chartEl.innerHTML = `
                <div class="dashboard-empty-state">
                    <i class="ph ph-file-text"></i>
                    <p class="text-sm">No bills generated yet for this school.</p>
                </div>
            `;
        } else {
            const rankStd = (s) => {
                const lower = s.toLowerCase();
                if (lower === 'nursery') return [0, 0, lower];
                if (lower === 'lkg') return [0, 1, lower];
                if (lower === 'ukg') return [0, 2, lower];
                const num = parseInt(lower.replace(/\D/g, ''), 10);
                if (!Number.isNaN(num)) return [1, num, lower];
                return [2, 0, lower];
            };
            const sorted = Array.from(stdStats.values()).sort((a, b) => {
                const ra = rankStd(a.std);
                const rb = rankStd(b.std);
                if (ra[0] !== rb[0]) return ra[0] - rb[0];
                if (ra[1] !== rb[1]) return ra[1] - rb[1];
                return ra[2].localeCompare(rb[2]);
            });
            const palette = ['#0EA5E9', '#10B981', '#6366F1', '#F59E0B', '#EC4899', '#14B8A6', '#8B5CF6', '#F97316'];
            const totalBillCount = sorted.reduce((acc, x) => acc + x.bills, 0) || 1;
            const maxBills = Math.max(...sorted.map(x => x.bills), 1);

            if (pieEl) {
                const radius = 58;
                const circumference = 2 * Math.PI * radius;
                let cumulativeOffset = 0;
                const slices = sorted.map((row, i) => {
                    const pct = row.bills / totalBillCount;
                    const dash = pct * circumference;
                    const color = palette[i % palette.length];
                    const el = `<circle cx="80" cy="80" r="${radius}" fill="transparent" stroke="${color}" stroke-width="24" stroke-dasharray="${dash} ${circumference}" stroke-dashoffset="-${cumulativeOffset}"></circle>`;
                    cumulativeOffset += dash;
                    return el;
                }).join('');
                pieEl.innerHTML = `
                    <svg width="160" height="160" viewBox="0 0 160 160" style="transform: rotate(-90deg);">
                        <circle cx="80" cy="80" r="${radius}" fill="transparent" stroke="#E2E8F0" stroke-width="24"></circle>
                        ${slices}
                    </svg>
                    <div class="text-xs text-muted" style="font-weight: 600;">${invoices.length} Total Bills</div>
                `;
            }

            chartEl.innerHTML = sorted.map((row, i) => {
                const pct = Math.round((row.bills / maxBills) * 100);
                const revStr = `₹${row.revenue.toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
                const color = palette[i % palette.length];
                return `
                    <div class="std-bar-row">
                        <span class="std-bar-label"><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${color};margin-right:6px;"></span>Std ${escapeHtml(row.std)}</span>
                        <div class="std-bar-track">
                            <div class="std-bar-fill" style="width: ${pct}%; background: ${color};"></div>
                        </div>
                        <span class="std-bar-metric">${row.bills} (${revStr})</span>
                    </div>
                `;
            }).join('');
        }
    }

    // 4b. Top Selling Articles (Paid invoices) & Low Stock Alerts
    const topArticlesEl = document.getElementById('dashboard-top-articles');
    const topArticlesBadge = document.getElementById('dashboard-top-articles-badge');
    if (topArticlesEl) {
        const articleTotals = new Map();
        let totalSoldUnits = 0;
        invoices.filter(i => String(i?.status || '').toLowerCase() === 'paid').forEach(inv => {
            (Array.isArray(inv?.items) ? inv.items : []).forEach(it => {
                const name = String(it?.item_name || it?.dress || '').trim();
                const qty = Number(it?.quantity || 0) || 0;
                const amt = qty * (Number(it?.unit_price || 0) || 0);
                if (!name || qty <= 0) return;
                totalSoldUnits += qty;
                if (!articleTotals.has(name)) articleTotals.set(name, { name, qty: 0, rev: 0 });
                const rec = articleTotals.get(name);
                rec.qty += qty;
                rec.rev += amt;
            });
        });
        if (topArticlesBadge) topArticlesBadge.textContent = `${totalSoldUnits} Sold`;
        const topList = Array.from(articleTotals.values()).sort((a, b) => b.qty - a.qty).slice(0, 6);
        if (!topList.length) {
            topArticlesEl.innerHTML = '<div class="dashboard-empty-state"><i class="ph ph-t-shirt"></i><p class="text-sm">No paid article sales yet.</p></div>';
        } else {
            const maxQty = Math.max(...topList.map(x => x.qty), 1);
            topArticlesEl.innerHTML = topList.map(row => `
                <div class="std-bar-row">
                    <span class="std-bar-label">${escapeHtml(row.name)}</span>
                    <div class="std-bar-track"><div class="std-bar-fill" style="width: ${Math.round((row.qty / maxQty) * 100)}%; background: #10B981;"></div></div>
                    <span class="std-bar-metric">${row.qty} pcs (₹${row.rev.toLocaleString('en-IN', { maximumFractionDigits: 0 })})</span>
                </div>
            `).join('');
        }
    }

    const lowStockEl = document.getElementById('dashboard-low-stock');
    const lowStockBadge = document.getElementById('dashboard-low-stock-badge');
    if (lowStockEl) {
        const lowRows = stockRows.filter(r => (Number(r?.stock) || 0) <= 30).sort((a, b) => (Number(a?.stock) || 0) - (Number(b?.stock) || 0)).slice(0, 6);
        if (lowStockBadge) lowStockBadge.textContent = `${lowRows.length} Alert${lowRows.length === 1 ? '' : 's'}`;
        if (!lowRows.length) {
            lowStockEl.innerHTML = '<div class="dashboard-empty-state"><i class="ph ph-check-circle"></i><p class="text-sm">All stock levels are healthy.</p></div>';
        } else {
            lowStockEl.innerHTML = lowRows.map(r => `
                <div class="activity-item">
                    <div>
                        <div style="font-weight: 600; font-size: 0.9rem;">${escapeHtml(r.item || '-')} ${r.size ? `(${escapeHtml(r.size)})` : ''}</div>
                        <div class="text-xs text-muted">${r.standard ? `Std ${escapeHtml(r.standard)}` : 'All'} ${r.gender ? `&middot; ${escapeHtml(r.gender)}` : ''}</div>
                    </div>
                    <span class="badge ${(Number(r.stock) || 0) <= 10 ? 'badge-danger' : 'badge-warning'}">${Number(r.stock) || 0} left</span>
                </div>
            `).join('');
        }
    }

    // 5. Recent Activities Feed
    if (activityEl) {
        if (!invoices.length) {
            activityEl.innerHTML = `
                <div class="dashboard-empty-state">
                    <i class="ph ph-clock-counter-clockwise"></i>
                    <p class="text-sm">No recent billing activity yet.</p>
                </div>
            `;
        } else {
            const recent = [...invoices]
                .sort((a, b) => new Date(b?.created_at || 0) - new Date(a?.created_at || 0))
                .slice(0, 8);
            activityEl.innerHTML = recent.map(inv => {
                const invNo = escapeHtml(String(inv?.invoice_number || `INV-${String(inv?.id || '').slice(0, 6)}`));
                const stName = escapeHtml(String(inv?.student_name || 'Student'));
                const stStd = escapeHtml(String(inv?.student_std || inv?.std || '-'));
                const status = String(inv?.status || 'Draft').trim();
                const isPaid = status.toLowerCase() === 'paid';
                const badgeCls = isPaid ? 'badge-success' : 'badge-warning';
                const amt = Number(inv?.total ?? inv?.amount ?? 0).toFixed(2);
                const dt = inv?.created_at ? new Date(inv.created_at).toLocaleString('en-IN', { dateStyle: 'short', timeStyle: 'short' }) : '';
                return `
                    <div class="activity-item">
                        <div>
                            <div style="font-weight: 600; font-size: 0.9rem;">${invNo} &middot; ${stName} <span class="text-muted text-sm">(Std ${stStd})</span></div>
                            <div class="text-xs text-muted">${escapeHtml(dt)} &middot; ${escapeHtml(String(inv?.payment_mode || 'cash').toUpperCase())}</div>
                        </div>
                        <div style="text-align: right;">
                            <div style="font-weight: 700;">₹${amt}</div>
                            <span class="badge ${badgeCls}">${escapeHtml(status)}</span>
                        </div>
                    </div>
                `;
            }).join('');
        }
    }
}

function refreshDashboardData() {
    if (!state.activeSchool?.id) return;
    Promise.all([
        fetchStudents({ force: true }),
        fetchInvoices({ force: true }),
    ]).finally(() => {
        loadStocks();
        renderDashboardOverview();
        showToast('Dashboard refreshed with latest live data.');
    });
}

function updateShoesSectionVisibility() {
    const cardShoes = document.getElementById('card-shoes');
    const navShoes = document.getElementById('nav-shoes');
    const targetSchoolId = 'b83340e5-e2ba-46e8-ab63-19f343fd3db3';
    const activeId = state.activeSchool?.id ? String(state.activeSchool.id) : '';
    const isAllowed = state.user?.role !== 'viewer' && activeId === targetSchoolId;

    if (cardShoes) cardShoes.classList.toggle('hidden', !isAllowed);
    if (navShoes) navShoes.classList.toggle('hidden', !isAllowed);
}

function resetSchoolScopedState() {
    state.students = [];
    state.invoices = [];
    state.stocks = [];
    state.posItems = [];
    state.shoeStocks = [];
    state.shoeInvoices = [];
    state.cart = {};
    state.cartTotal = 0;
    state.activeBillingStudent = null;
    state.lastStudentsFetchedAt = 0;
    state.lastInvoicesFetchedAt = 0;
    state.studentsCurrentPage = 1;
    state.invoicesCurrentPage = 1;
    state.parentsCurrentPage = 1;
    state.stocksCurrentPage = 1;
    state.analytics = null;
    renderDashboardOverview();
}

function continueWorkerToDashboard() {
    // For workers: automatically select first available school and proceed to dashboard
    if (!state.schools || state.schools.length === 0) {
        showToast('No schools available. Please contact administrator.', 'error');
        return;
    }

    resetSchoolScopedState();
    // Auto-select the first school for workers
    state.activeSchool = state.schools[0];
    persistActiveSchoolSession();

    document.getElementById('active-school-name').textContent = state.activeSchool.name;
    updateTopbarUserInfo();

    // Show admin-only sections except shoe stock (controlled strictly by updateShoesSectionVisibility)
    document.querySelectorAll('.admin-only').forEach(el => {
        if (el.id !== 'card-shoes' && el.id !== 'nav-shoes') {
            el.classList.remove('hidden');
        }
    });
    updateShoesSectionVisibility();

    showView('app-shell');
    persistActiveTabSession('dashboard');
    switchNav('dashboard');

    loadUniformCatalog().finally(() => {
        fetchStudents({ force: true });
        fetchInvoices({ force: true });
        loadStocks();
    });
}

function continueToDashboard() {
    const schoolId = document.getElementById('school-dropdown')?.value;
    if (!schoolId) {
        showToast('Please select a school first.', 'error');
        return;
    }

    resetSchoolScopedState();
    state.activeSchool = state.schools.find(s => s.id === schoolId) || null;
    if (!state.activeSchool) return;
    persistActiveSchoolSession();

    document.getElementById('active-school-name').textContent = state.activeSchool.name;
    updateTopbarUserInfo();

    if (state.user?.role === 'viewer') {
        applyViewerAccess();
    } else {
        // Show admin-only sections except shoe stock (controlled strictly by updateShoesSectionVisibility)
        document.querySelectorAll('.admin-only').forEach(el => {
            if (el.id !== 'card-shoes' && el.id !== 'nav-shoes') {
                el.classList.remove('hidden');
            }
        });
        updateShoesSectionVisibility();
    }

    showView('app-shell');
    persistActiveTabSession('dashboard');
    switchNav('dashboard');

    loadUniformCatalog().finally(() => {
        fetchStudents({ force: true });
        fetchInvoices({ force: true });
        loadStocks();
    });
}

function logout() {
    state.user = null;
    state.activeSchool = null;
    state.activeBillingStudent = null;
    state.cart = {};
    state.paymentMode = 'cash';
    persistActiveBillingStudentSession('');
    clearPersistedSession();
    showView('view-login');
}

function handleChangePassword(e) {
    e.preventDefault();

    const currentPassword = String(document.getElementById('current-password')?.value || '').trim();
    const newPassword = String(document.getElementById('new-password')?.value || '').trim();
    const confirmPassword = String(document.getElementById('confirm-new-password')?.value || '').trim();

    if (!currentPassword || !newPassword || !confirmPassword) {
        showToast('All password fields are required.', 'error');
        return;
    }

    if (newPassword !== confirmPassword) {
        showToast('New passwords do not match.', 'error');
        return;
    }

    fetch(`${API_BASE}/change-password`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            user_id: state.user?.id,
            email: state.user?.email,
            current_password: currentPassword,
            new_password: newPassword,
        }),
    })
        .then(res => res.json().then(data => ({ status: res.status, data })))
        .then(({ status, data }) => {
            if (status >= 200 && status < 300) {
                showToast(data?.message || 'Password updated successfully');
                closeModal('change-password-modal');
                document.getElementById('change-password-form')?.reset();
                return;
            }

            showToast(data?.message || 'Failed to update password', 'error');
        })
        .catch(err => {
            console.error('handleChangePassword error', err);
            showToast('Connection error while updating password', 'error');
        });
}

function getStudentsInWorkOrder() {
    return [...state.students].sort((a, b) => {
        const aNo = Number.parseInt(String(a?.sNo || ''), 10);
        const bNo = Number.parseInt(String(b?.sNo || ''), 10);

        if (!Number.isNaN(aNo) && !Number.isNaN(bNo) && aNo !== bNo) {
            return aNo - bNo;
        }

        return String(a?.name || '').localeCompare(String(b?.name || ''));
    });
}

function renderStudentsTable(filterText = '', resetPage = false) {
    const tbody = document.querySelector('#students-table tbody');
    const tableWrapper = document.getElementById('students-table')?.parentElement;
    const empty = document.getElementById('empty-students');
    const paginationControls = document.getElementById('students-pagination');
    if (!tbody) return;

    if (resetPage) {
        state.studentsCurrentPage = 1;
    }

    const lower = String(filterText || '').toLowerCase();
    const filtered = state.students.filter(s =>
        s.name.toLowerCase().includes(lower) ||
        s.std.toLowerCase().includes(lower) ||
        String(s.house || '').toLowerCase().includes(lower)
    );

    tbody.innerHTML = '';

    if (!filtered.length) {
        if (empty) empty.classList.remove('hidden');
        if (tableWrapper) tableWrapper.classList.add('hidden');
        if (paginationControls) paginationControls.style.display = 'none';
        return;
    }

    if (empty) empty.classList.add('hidden');
    if (tableWrapper) tableWrapper.classList.remove('hidden');
    if (paginationControls) paginationControls.style.display = 'flex';

    const totalPages = Math.ceil(filtered.length / STUDENTS_PER_PAGE) || 1;
    if (state.studentsCurrentPage > totalPages) state.studentsCurrentPage = totalPages;
    if (state.studentsCurrentPage < 1) state.studentsCurrentPage = 1;

    const startIndex = (state.studentsCurrentPage - 1) * STUDENTS_PER_PAGE;
    const endIndex = Math.min(startIndex + STUDENTS_PER_PAGE, filtered.length);
    const paginated = filtered.slice(startIndex, endIndex);

    const pageInfo = document.getElementById('students-page-info');
    const btnPrev = document.getElementById('btn-prev-page');
    const btnNext = document.getElementById('btn-next-page');

    if (pageInfo) pageInfo.textContent = `Page ${state.studentsCurrentPage} of ${totalPages}`;
    if (btnPrev) btnPrev.disabled = state.studentsCurrentPage === 1;
    if (btnNext) btnNext.disabled = state.studentsCurrentPage === totalPages;

    paginated.forEach(s => {
        const tr = document.createElement('tr');
        tr.setAttribute('data-student-id', String(s.id || ''));
        tr.innerHTML = `
            <td><input type="checkbox" onchange="toggleStudentSelection('${s.id}', this.checked)"></td>
            <td>#${s.sNo}</td>
            <td><span class="badge badge-outline">${s.std}</span></td>
            <td class="font-medium">${s.name}</td>
            <td>${s.gender || '-'}</td>
            <td>${s.house || '-'}</td>
            <td>${s.phone}</td>
            <td class="text-right">
                <div class="dropdown" id="dropdown-${s.id}">
                    <button class="dropdown-toggle" onclick="toggleDropdown('${s.id}')"><i class="ph ph-dots-three"></i></button>
                    <div class="dropdown-menu">
                        <button class="dropdown-item admin-only" onclick="editStudent('${s.id}')"><i class="ph ph-pencil-simple" style="margin-right: .5rem;"></i> Edit</button>
                        <button class="dropdown-item" onclick="startBillingForStudent('${s.id}')"><i class="ph ph-receipt" style="margin-right: .5rem;"></i> Create Invoice</button>
                    </div>
                </div>
            </td>
        `;
        // When a student row is clicked, open their latest invoice in fullscreen modal
        tr.addEventListener('click', (e) => {
            // Ignore clicks on inputs or dropdown toggles inside the row
            if (e.target.closest('input') || e.target.closest('.dropdown') || e.target.closest('button')) return;
            const latest = getLatestPaidInvoiceByStudentId(s.id) || getLatestInvoiceByStudentId(s.id);
            if (latest && latest.id) {
                openGeneratedInvoice(String(latest.id));
                // Open fullscreen version of the modal
                const modal = document.getElementById('bill-draft-modal');
                if (modal) {
                    modal.classList.add('modal-fullscreen');
                    document.body.style.overflow = 'hidden';
                }
            } else {
                showToast('No invoice found for this student', 'error');
            }
        });

        tbody.appendChild(tr);
    });

    // Show all row actions for both admin and worker.
    document.querySelectorAll('.admin-only').forEach(el => el.classList.remove('hidden'));

    if (pendingStudentFocusId) {
        const row = Array.from(tbody.querySelectorAll('tr')).find((tr) =>
            String(tr.getAttribute('data-student-id') || '') === String(pendingStudentFocusId)
        );

        if (row) {
            row.scrollIntoView({ behavior: 'smooth', block: 'center' });
            row.style.transition = 'background-color 0.25s ease';
            row.style.backgroundColor = 'rgba(45, 212, 191, 0.2)';
            window.setTimeout(() => {
                row.style.backgroundColor = '';
            }, 1800);
        }

        pendingStudentFocusId = null;
    }
}

function changeStudentsPage(delta) {
    state.studentsCurrentPage += delta;
    renderStudentsTable(document.getElementById('search-student')?.value || '', false);
}

function renderParentsTable() {
    const tbody = document.querySelector('#parents-table tbody');
    if (!tbody) return;
    tbody.innerHTML = '';

    const totalParents = state.students.length;
    const totalPages = Math.ceil(totalParents / PARENTS_PER_PAGE) || 1;

    // Bound current page
    if (state.parentsCurrentPage > totalPages) {
        state.parentsCurrentPage = totalPages;
    }
    if (state.parentsCurrentPage < 1) {
        state.parentsCurrentPage = 1;
    }

    const startIndex = (state.parentsCurrentPage - 1) * PARENTS_PER_PAGE;
    const endIndex = startIndex + PARENTS_PER_PAGE;
    const pageParents = state.students.slice(startIndex, endIndex);

    pageParents.forEach(s => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td class="font-medium">${escapeHtml(s.name || '-')}</td>
            <td>${escapeHtml(s.parent || '-')}</td>
            <td>${escapeHtml(s.phone || '-')}</td>
            <td>${escapeHtml(s.address || '-')}</td>
            <td class="text-right"><button type="button" class="btn btn-icon-small" onclick="openEditParentModal('${s.id}')" title="Edit Parent Details"><i class="ph ph-pencil-simple"></i></button></td>
        `;
        tbody.appendChild(tr);
    });

    const paginationContainer = document.getElementById('parents-pagination');
    if (paginationContainer) {
        if (totalParents === 0) {
            paginationContainer.style.display = 'none';
        } else {
            paginationContainer.style.display = 'flex';
            const prevDisabled = state.parentsCurrentPage === 1 ? 'disabled' : '';
            const nextDisabled = state.parentsCurrentPage === totalPages ? 'disabled' : '';
            paginationContainer.innerHTML = `
                <div class="premium-pagination">
                    <button class="pag-btn pag-prev" onclick="changeParentsPage(-1)" ${prevDisabled}>
                        <i class="ph ph-chevron-left"></i> Previous
                    </button>
                    <span class="pag-info">Page ${state.parentsCurrentPage} of ${totalPages}</span>
                    <button class="pag-btn pag-next" onclick="changeParentsPage(1)" ${nextDisabled}>
                        Next <i class="ph ph-chevron-right"></i>
                    </button>
                </div>
            `;
        }
    }
}

function changeParentsPage(delta) {
    state.parentsCurrentPage += delta;
    renderParentsTable();
}

function goToParentsPage(pageNum) {
    state.parentsCurrentPage = pageNum;
    renderParentsTable();
}

function getLatestInvoiceByStudentId(studentId) {
    const id = String(studentId || '');
    const related = state.invoices.filter(inv => String(inv.student_id || '') === id);
    if (!related.length) return null;

    related.sort((a, b) => {
        const aTime = Date.parse(a.created_at || '') || 0;
        const bTime = Date.parse(b.created_at || '') || 0;
        return bTime - aTime;
    });

    return related[0];
}

function getLatestPaidInvoiceByStudentId(studentId) {
    const id = String(studentId || '');
    const related = state.invoices.filter(inv =>
        String(inv.student_id || '') === id && String(inv.status || '').toLowerCase() === 'paid'
    );
    if (!related.length) return null;

    related.sort((a, b) => {
        const aTime = Date.parse(a.created_at || '') || 0;
        const bTime = Date.parse(b.created_at || '') || 0;
        return bTime - aTime;
    });

    return related[0];
}

function setInvoiceDateFilter(value) {
    state.invoiceDateFilter = String(value || '').trim();
    state.invoicesCurrentPage = 1;
    fetchInvoices({ force: true, page: 1 });
}

function clearInvoiceDateFilter() {
    state.invoiceDateFilter = '';
    const dateEl = document.getElementById('export-sale-date-input');
    if (dateEl) dateEl.value = '';
    state.invoicesCurrentPage = 1;
    fetchInvoices({ force: true, page: 1 });
}

function toLocalYMD(rawDate) {
    if (!rawDate) return '';
    const d = new Date(rawDate);
    if (isNaN(d.getTime())) return '';
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function renderBillingStudentsTable(filterText = '', resetPage = false) {
    const tbody = document.querySelector('#billing-invoices-table tbody');
    const table = document.getElementById('billing-invoices-table');
    const tableWrapper = table?.parentElement;
    const empty = document.getElementById('empty-billing-students');
    const paginationControls = document.getElementById('billing-invoices-pagination');
    if (!tbody) return;

    if (resetPage) {
        state.invoicesCurrentPage = 1;
    }

    const lower = String(filterText || '').toLowerCase();
    const filtered = state.invoices.filter(inv => {
        const status = String(inv.status || '').trim().toLowerCase();
        if (state.invoiceStatusFilter !== 'all' && status !== state.invoiceStatusFilter) return false;
        if (state.invoiceDateFilter) {
            const invYmd = toLocalYMD(inv.sale_date || inv.invoice_date || inv.created_at);
            if (!invYmd || invYmd > state.invoiceDateFilter) return false;
        }
        const invoiceId = String(inv.id || '').toLowerCase();
        const fallbackId = String(inv.id || 'NA').split('-')[0].toUpperCase();
        let invoiceNumber = String(inv.invoice_number || `INV-${fallbackId}`).toUpperCase();
        if (invoiceNumber.length > 20 && invoiceNumber.includes('-')) invoiceNumber = 'INV-' + invoiceNumber.split('-')[1];
        invoiceNumber = invoiceNumber.toLowerCase();
        const studentName = String(inv.student_name || '').toLowerCase();
        const studentStd = String(inv.student_std || inv.std || '').toLowerCase();
        const statusText = String(inv.status || '').toLowerCase();
        const paymentMode = String(inv.payment_mode || '').toLowerCase();
        const createdAt = String(inv.created_at || '').toLowerCase();
        return (
            invoiceId.includes(lower) ||
            invoiceNumber.includes(lower) ||
            studentName.includes(lower) ||
            studentStd.includes(lower) ||
            paymentMode.includes(lower) ||
            statusText.includes(lower) ||
            createdAt.includes(lower)
        );
    });

    filtered.sort((a, b) => {
        const aTime = Date.parse(a.created_at || '') || 0;
        const bTime = Date.parse(b.created_at || '') || 0;
        return bTime - aTime;
    });

    tbody.innerHTML = '';

    if (!filtered.length) {
        if (empty) empty.classList.remove('hidden');
        if (table) table.classList.add('hidden');
        if (paginationControls) paginationControls.style.display = 'none';
        return;
    }

    if (empty) empty.classList.add('hidden');
    if (table) table.classList.remove('hidden');
    if (tableWrapper) tableWrapper.classList.remove('hidden');

    const totalPages = state.invoicesTotalPages || Math.ceil(filtered.length / INVOICES_PER_PAGE) || 1;
    if (state.invoicesCurrentPage > totalPages) state.invoicesCurrentPage = totalPages;
    if (state.invoicesCurrentPage < 1) state.invoicesCurrentPage = 1;

    // Server already returns 1 page of <= INVOICES_PER_PAGE rows when paginated
    const paginated = filtered.length > INVOICES_PER_PAGE
        ? filtered.slice((state.invoicesCurrentPage - 1) * INVOICES_PER_PAGE, state.invoicesCurrentPage * INVOICES_PER_PAGE)
        : filtered;

    const pageInfo = document.getElementById('billing-invoices-page-info');
    const btnPrev = document.getElementById('btn-prev-billing-invoices-page');
    const btnNext = document.getElementById('btn-next-billing-invoices-page');

    if (pageInfo) pageInfo.textContent = `Page ${state.invoicesCurrentPage} of ${totalPages}`;
    if (btnPrev) btnPrev.disabled = state.invoicesCurrentPage === 1;
    if (btnNext) btnNext.disabled = state.invoicesCurrentPage === totalPages;
    if (paginationControls) paginationControls.style.display = filtered.length > 0 ? 'flex' : 'none';

    paginated.forEach(inv => {
        const amount = Number(inv.total ?? inv.amount ?? 0);
        const status = inv.status || 'Pending';
        const paymentMode = (inv.payment_mode || 'cash').toUpperCase();
        const statusCls = status === 'Paid' ? 'badge-success' : (status === 'Draft' ? 'badge-outline' : 'badge-warning');

        const tr = document.createElement('tr');
        const invDate = inv?.created_at ? new Date(inv.created_at) : null;
        const invDateText = invDate ? invDate.toLocaleDateString('en-IN') : '-';

        tr.innerHTML = `
            <td class="font-medium">${(() => {
                let num = String(inv.invoice_number || `INV-${String(inv.id || 'NA').split('-')[0].toUpperCase()}`);
                if (num.length > 20 && num.includes('-')) num = 'INV-' + num.split('-')[1].toUpperCase();
                return num;
            })()}</td>
            <td>${escapeHtml(inv.student_name || '-')}</td>
            <td>
                <div class="font-medium">${escapeHtml(inv.student_parent || '-')}</div>
                <div class="text-xs text-muted">${escapeHtml(inv.student_mobile || '')}</div>
            </td>
            <td><span class="badge badge-outline">${escapeHtml(inv.student_std || inv.std || '-')}</span></td>
            <td>${invDateText}</td>
            <td><span class="badge badge-secondary">${paymentMode}</span></td>
            <td class="font-bold text-primary">₹${amount.toFixed(2)}</td>
            <td>
                <span class="badge ${statusCls}">${status}</span>
                ${state.returnedInvoiceIds?.has(String(inv.id)) ? '<span class="badge badge-warning" style="margin-left:4px;">Returned</span>' : ''}
            </td>
            <td class="text-right">
                <button class="btn btn-outline btn-sm" style="color:var(--danger);" onclick="handleReturnInvoiceClick(event, '${inv.id}')" title="Return Items"><i class="ph ph-arrow-u-up-left"></i> Return</button>
                <button class="btn btn-outline btn-sm" style="color:var(--danger); border-color:var(--danger); margin-left:0.4rem;" onclick="deleteInvoice(event, '${inv.id}')" title="Delete this invoice and restore stock"><i class="ph ph-trash"></i> Delete</button>
            </td>
        `;
        // Make invoice rows clickable to view invoice fullscreen
        tr.addEventListener('click', (e) => {
            if (e.target.closest('button') || e.target.closest('.dropdown')) return;
            openGeneratedInvoice(String(inv.id));
            const modal = document.getElementById('bill-draft-modal');
            if (modal) {
                modal.classList.add('modal-fullscreen');
                document.body.style.overflow = 'hidden';
            }
        });

        tbody.appendChild(tr);
    });
}

function changeInvoicesPage(delta) {
    const next = Math.max(1, Math.min(state.invoicesTotalPages || 1, (state.invoicesCurrentPage || 1) + delta));
    fetchInvoices({ force: true, page: next });
}

window.deleteInvoice = function (event, invoiceId) {
    if (event) event.stopPropagation();
    if (!invoiceId) return;

    const ok = window.confirm('Delete this invoice? All invoice items will be removed and stock will be restored.');
    if (!ok) return;

    showLoadingOverlay('Deleting invoice, please wait...', 'Restoring stock quantities');

    fetch(`${API_BASE}/invoices/${invoiceId}`, {
        method: 'DELETE',
    })
        .then(res => res.json().then(data => ({ status: res.status, data })))
        .then(({ status, data }) => {
            if (status >= 200 && status < 300) {
                showToast(data?.message || 'Invoice deleted and stock restored successfully.');
                fetchInvoices({ force: true }).finally(() => {
                    if (state.activeSchool?.id) loadStocks();
                    hideLoadingOverlay();
                });
                return;
            }
            hideLoadingOverlay();
            showToast(data?.message || 'Failed to delete invoice.', 'error');
        })
        .catch(err => {
            hideLoadingOverlay();
            console.error('deleteInvoice error', err);
            showToast('Connection error while deleting invoice.', 'error');
        });
};

function handleReturnInvoiceClick(e, invoiceId) {
    if (e) e.stopPropagation();
    openReturnModal(invoiceId);
}

window.viewInvoice = function (event, invoiceId) {
    if (event) event.stopPropagation();
    if (!invoiceId) return;
    openGeneratedInvoice(String(invoiceId));
};

window.openReturnModal = function (invoiceId) {
    if (!invoiceId) return;

    fetch(`${API_BASE}/invoices/${invoiceId}/details`)
        .then(res => res.json())
        .then(data => {
            const items = Array.isArray(data?.items) ? data.items : [];
            const tbody = document.querySelector('#return-items-table tbody');
            tbody.innerHTML = '';

            if (items.length === 0) {
                tbody.innerHTML = '<tr><td colspan="4" class="text-center text-muted">No items available to return</td></tr>';
            } else {
                items.forEach(item => {
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td>${getDisplayItemName(item.item_name || item.dress, data?.student?.std)}${item.size && item.size !== '-' ? ` (${item.size})` : ''}</td>
                        <td class="font-medium">${item.quantity}</td>
                        <td>₹${Number(item.unit_price || 0).toFixed(2)}</td>
                        <td class="text-right">
                            <button class="btn btn-icon-small btn-outline" style="color:var(--danger); border-color:var(--danger)" onclick="confirmReturnItem('${invoiceId}', '${item.id}')" title="Return this item"><i class="ph ph-arrow-u-up-left"></i> Return</button>
                        </td>
                    `;
                    tbody.appendChild(tr);
                });
            }
            openModal('return-items-modal');
        })
        .catch(err => {
            console.error('Failed to load invoice items:', err);
            showToast('Failed to load items for return', 'error');
        });
}

window.confirmReturnItem = function (invoiceId, itemId) {
    if (!confirm('Are you sure you want to return this item? Inventory will be updated and the invoice total will be modified.')) return;

    fetch(`${API_BASE}/invoices/${invoiceId}/return-item/${itemId}`, {
        method: 'POST'
    })
        .then(res => res.json().then(data => ({ status: res.status, data })))
        .then(result => {
            if (result.status >= 200 && result.status < 300) {
                showToast(result.data.message || 'Item returned and stock restored');
                state.returnedInvoiceIds.add(String(invoiceId));
                try {
                    localStorage.setItem('sut_returned_invoices', JSON.stringify(Array.from(state.returnedInvoiceIds)));
                } catch (e) {}

                // Auto reload visual state in real time (invoices, stocks, dashboard)
                fetchInvoices({ force: true });
                loadStocks();

                if (result.data.deleted) {
                    closeModal('return-items-modal');
                } else {
                    openReturnModal(invoiceId);
                }
            } else {
                showToast(result.data.message || 'Failed to return item', 'error');
            }
        })
        .catch(err => {
            console.error('Return item error:', err);
            showToast('Connection error while returning item', 'error');
        });
}

function openGeneratedInvoice(invoiceId) {
    if (!invoiceId) return;

    const cachedInvoice = Array.isArray(state.invoices)
        ? state.invoices.find(inv => String(inv?.id || '') === String(invoiceId || ''))
        : null;

    const cachedItems = Array.isArray(cachedInvoice?.items) && cachedInvoice.items.length
        ? cachedInvoice.items
        : getCachedInvoiceItems(invoiceId);
    console.log('[debug] openGeneratedInvoice: invoiceId=', invoiceId, 'cachedItemsLen=', (cachedItems && cachedItems.length) || 0);
    fetch(`${API_BASE}/invoices/${invoiceId}/details`)
        .then(res => res.json())
        .then(data => {
            const invoice = data?.invoice || null;
            const fetchedItems = Array.isArray(data?.items) ? data.items : [];
            const items = fetchedItems.length >= cachedItems.length ? fetchedItems : cachedItems;
            console.log('[debug] openGeneratedInvoice: fetchedItemsLen=', fetchedItems.length, 'usingItemsLen=', items.length);
            const student = data?.student || null;
            const schoolName = data?.school_name || state.activeSchool?.name || '-';
            if (!invoice) {
                showToast('Invoice details not found', 'error');
                return;
            }
            if (items.length) cacheInvoiceItems(invoiceId, items);
            renderPaperBillFromSavedInvoice(invoice, items, student, schoolName);
        })
        .catch(err => {
            console.error('openGeneratedInvoice error', err);
            showToast('Failed to load invoice details', 'error');
        });
}

function setPaperBillText(baseId, value) {
    const el = document.getElementById(baseId);
    if (el) el.textContent = value;
}

function setPaperBillRows(rowsHtml) {
    const tbody = document.getElementById('pb-items-body');
    if (tbody) tbody.innerHTML = rowsHtml;
}

function setPaperBillStatusStamp(statusText, isPaid) {
    const stamp = document.getElementById('pb-status-stamp');
    if (!stamp) return;
    stamp.textContent = statusText;
    stamp.className = 'paper-bill-status-stamp' + (isPaid ? ' paid' : '');
}

function setPaperBillUtr(mode, utrNo) {
    const normalizedMode = String(mode || 'cash').toLowerCase();
    const normalizedUtr = String(utrNo || '').trim();

    const pmEl = document.getElementById('pb-payment-mode');
    if (pmEl) {
        if (normalizedMode === 'online') {
            pmEl.textContent = 'Online Payment';
        } else {
            pmEl.textContent = 'Cash';
        }
    }

    [
        { rowId: 'pb-utr-row', valueId: 'pb-utr' },
    ].forEach(({ rowId, valueId }) => {
        const rowEl = document.getElementById(rowId);
        const valueEl = document.getElementById(valueId);
        if (!rowEl || !valueEl) return;

        if (normalizedMode === 'online' && normalizedUtr) {
            valueEl.textContent = normalizedUtr;
            rowEl.style.display = 'flex';
        } else {
            rowEl.style.display = 'none';
        }
    });
}


function getPaperBillDisplayQuantities(line, fallbackQuantity = 0) {
    const quantity = Number(fallbackQuantity || line?.quantity || 0);
    const rawShipped = Number(line?.quantity_shipped);
    const rawPending = Number(line?.quantity_pending);
    const rawPendingFlag = line?.is_pending;
    const isPending = rawPendingFlag === true || rawPendingFlag === 1 || String(rawPendingFlag) === '1' || String(rawPendingFlag).toLowerCase() === 'true';

    let qtyShipped = Number.isFinite(rawShipped) ? rawShipped : NaN;
    let qtyPending = Number.isFinite(rawPending) ? rawPending : NaN;

    if (!Number.isFinite(qtyShipped) || !Number.isFinite(qtyPending)) {
        if (isPending) {
            qtyShipped = 0;
            qtyPending = quantity;
        } else {
            qtyShipped = quantity;
            qtyPending = 0;
        }
    }

    return {
        quantity,
        qtyShipped: Math.max(0, Number(qtyShipped || 0)),
        qtyPending: Math.max(0, Number(qtyPending || 0)),
        isPending,
    };
}

function renderPaperBillFromSavedInvoice(invoice, items, student, schoolName) {
    const fallbackId = String(invoice?.id || 'NA').split('-')[0].toUpperCase();
    let invoiceLabel = String(invoice?.invoice_number || `INV-${fallbackId}`);
    if (invoiceLabel.length > 20 && invoiceLabel.includes('-')) {
        invoiceLabel = 'INV-' + invoiceLabel.split('-')[1].toUpperCase();
    }
    const invoiceDate = invoice?.created_at ? new Date(invoice.created_at) : new Date();

    setPaperBillText('pb-invoice-id', invoiceLabel);
    setPaperBillText('pb-date', invoiceDate.toLocaleDateString('en-IN'));
    setPaperBillText('pb-time', invoiceDate.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }));
    setPaperBillText('pb-student-name', student?.student_name || student?.name || '-');
    setPaperBillText('pb-student-std', student?.std || '-');
    setPaperBillText('pb-student-roll', student?.sr_no || '-');
    setPaperBillText('pb-school-name', schoolName);
    setPaperBillText('pb-phone', student?.mobile_no || student?.phone || '-');
    setPaperBillText('pb-barcode-label', invoiceLabel);

    let subtotal = 0;
    const rowsHtml = [];
    items.forEach((line, index) => {
        const { quantity, qtyShipped, qtyPending, isPending } = getPaperBillDisplayQuantities(line);
        const unitPrice = Number(line?.unit_price || 0);
        const lineTotal = quantity * unitPrice;
        subtotal += lineTotal;
        const rowStyle = isPending ? 'style="background-color: #ffebee; text-decoration: line-through; opacity: 0.85;"' : '';
        const pendingDescription = isPending ? ' <span style="color: #d32f2f; font-style: italic;">(This item is pending)</span>' : '';
        const pendingColumnContent = `<span style="color: ${qtyPending > 0 ? '#d32f2f' : '#2e7d32'}; font-weight: bold;">${qtyPending}</span>`;

        const sizeVal = String(line?.size || '').trim();
        const sizePrefix = (sizeVal && sizeVal !== '-') ? `[Size: ${sizeVal}] ` : '';

        rowsHtml.push(`
            <tr ${rowStyle}>
            <td style="text-align:center">${index + 1}</td>
            <td>${sizePrefix}${getDisplayItemName(line?.item_name || line?.dress || '-', student?.std || student?.student_std)}${pendingDescription}</td>
            <td style="text-align:center; font-weight: bold;">${pendingColumnContent}</td>
            <td style="text-align:center; font-weight: bold;">${quantity}</td>
            <td style="text-align:right">₹${unitPrice.toFixed(2)}</td>
            <td style="text-align:right">₹${lineTotal.toFixed(2)}</td>
            </tr>
        `);
    });
    setPaperBillRows(rowsHtml.join(''));

    const grandTotal = Number(invoice?.total ?? subtotal ?? 0);
    setPaperBillText('pb-subtotal', `₹${subtotal.toFixed(2)}`);
    setPaperBillText('pb-total', `₹${grandTotal.toFixed(2)}`);
    setPaperBillText('pb-amount-words', `Rupees ${Math.round(grandTotal)} Only`);

    // Determine display status from items: if any item pending, show DRAFT; otherwise use invoice status (or PAID)
    const hasPendingItems = items.some(item => {
        const raw = item?.is_pending;
        const inferredPending = raw === true || raw === 1 || String(raw) === '1' || String(raw).toLowerCase() === 'true';
        const explicitPending = Number(item?.quantity_pending || 0) > 0;
        return inferredPending || explicitPending;
    });
    const displayStatus = hasPendingItems ? 'DRAFT' : String(invoice?.status || 'PAID').toUpperCase();
    setPaperBillStatusStamp(displayStatus, displayStatus === 'PAID');

    // Show pending items warning if any exist
    const notesElements = document.querySelectorAll('#pb-notes');
    notesElements.forEach(notesEl => {
        if (hasPendingItems) {
            notesEl.innerHTML = '<strong style="color: #d32f2f;">⚠ PENDING ITEMS - Strikethrough items are unavailable</strong>';
            notesEl.style.display = 'block';
        } else {
            notesEl.style.display = 'none';
        }
    });

    // Payment mode and UTR
    const paymentMode = String(invoice?.payment_mode || 'cash');
    const utrNo = String(invoice?.utr_no || '').trim();
    setPaperBillUtr(paymentMode, utrNo);

    openModal('bill-draft-modal');
}

// Helper to resolve invoice items without N+1 request storms:
// Uses inv.items already returned by /invoices/school/<id>, and only fetches /details
// (with bounded concurrency) when inv.items is not present.
async function resolveInvoiceItemsBatch(invoices, concurrency = 5) {
    const results = new Array(invoices.length);
    let nextIndex = 0;

    async function worker() {
        while (nextIndex < invoices.length) {
            const idx = nextIndex++;
            const inv = invoices[idx];
            if (Array.isArray(inv?.items)) {
                results[idx] = inv.items;
                continue;
            }
            try {
                const res = await fetch(`${API_BASE}/invoices/${encodeURIComponent(inv.id)}/details`);
                const payload = await res.json();
                const items = Array.isArray(payload?.items) ? payload.items : [];
                if (inv) inv.items = items;
                results[idx] = items;
            } catch (err) {
                console.warn('resolveInvoiceItemsBatch: failed to fetch details for invoice', inv?.id, err);
                results[idx] = getCachedInvoiceItems(inv?.id) || [];
            }
        }
    }

    const workers = Array.from({ length: Math.min(concurrency, invoices.length) }, () => worker());
    await Promise.all(workers);
    return results;
}

function exportDateSaleXls() {
    const dateInput = document.getElementById('export-sale-date-input');
    const selectedDate = String(dateInput?.value || '').trim();
    if (!selectedDate) {
        showToast('Please select a date from the calendar first.', 'warning');
        return;
    }
    return exportTotalSaleXls(selectedDate);
}

async function exportTotalSaleXls(targetDate = null) {
    try {
        if (typeof XLSX === 'undefined') {
            showToast('XLS export library not loaded.', 'error');
            console.error('exportTotalSaleXls: XLSX library not found');
            return;
        }

        if (!state.activeSchool?.id) {
            showToast('Select a school first.', 'error');
            console.error('exportTotalSaleXls: No active school');
            return;
        }

        const isDateFiltered = typeof targetDate === 'string' && targetDate.length > 0;
        const onlyToday = targetDate === true;
        console.log('exportTotalSaleXls: Starting for school', state.activeSchool?.id, 'targetDate:', targetDate);
        showToast(isDateFiltered ? `Preparing sales export for ${targetDate}...` : 'Preparing total sale export...', 'info');

        let invoiceSource = Array.isArray(state.invoices) ? [...state.invoices] : [];

        try {
            const response = await fetch(`${API_BASE}/invoices/school/${encodeURIComponent(state.activeSchool.id)}`);
            if (response.ok) {
                const payload = await response.json();
                if (Array.isArray(payload?.data)) {
                    invoiceSource = payload.data;
                }
            } else {
                console.warn('exportTotalSaleXls: Invoice list request failed, using cached invoices instead', response.status);
            }
        } catch (error) {
            console.warn('exportTotalSaleXls: Falling back to cached invoice list for export', error);
        }

        const matchesDate = (inv) => {
            const rawDate = inv?.sale_date || inv?.invoice_date || inv?.created_at || '';
            if (!rawDate) return false;
            const date = new Date(rawDate);
            if (isNaN(date.getTime())) return false;
            const yyyy = date.getFullYear();
            const mm = String(date.getMonth() + 1).padStart(2, '0');
            const dd = String(date.getDate()).padStart(2, '0');
            const localStr = `${yyyy}-${mm}-${dd}`;
            if (isDateFiltered) return localStr === targetDate;
            if (onlyToday) {
                const now = new Date();
                return date.getDate() === now.getDate() &&
                       date.getMonth() === now.getMonth() &&
                       date.getFullYear() === now.getFullYear();
            }
            return true;
        };

        const activeFilter = String(state.invoiceStatusFilter || 'all').toLowerCase();
        const isPuneSchool = (state.activeSchool?.id === 'e381a12e-ab05-426a-adc1-016369954b11' ||
                              String(state.activeSchool?.name || '').toLowerCase().includes('pune'));

        let paidInvoices = invoiceSource.filter(inv => {
            const status = String(inv?.status || '').trim().toLowerCase();
            if (activeFilter === 'draft') return status === 'draft';
            if (activeFilter === 'paid') return status === 'paid';
            if (isPuneSchool) return status === 'paid' || status === 'draft';
            return status === 'paid';
        });

        if (isDateFiltered || onlyToday) {
            paidInvoices = paidInvoices.filter(inv => matchesDate(inv));
        } else if (state.invoiceDateFilter) {
            paidInvoices = paidInvoices.filter(inv => {
                const invYmd = toLocalYMD(inv?.sale_date || inv?.invoice_date || inv?.created_at);
                return invYmd && invYmd <= state.invoiceDateFilter;
            });
        }

        console.log('exportTotalSaleXls: Invoices for export:', paidInvoices.length);

        if (!paidInvoices.length) {
            showToast(isDateFiltered ? `No ${activeFilter === 'draft' ? 'draft' : 'paid'} sales found for ${targetDate}.` : 'No matching invoices found to export.', 'warning');
            return;
        }

        console.log('exportTotalSaleXls: Processing export logic...');
        const schoolName = String(state.activeSchool?.name || 'School').replace(/[^a-z0-9]+/gi, '_');
        const dateText = isDateFiltered ? targetDate : new Date().toISOString().slice(0, 10);
        const fileName = isDateFiltered
            ? `${schoolName}_sales_${targetDate}.xlsx`
            : `${schoolName}_total_sale_${dateText}.xlsx`;
        console.log('exportTotalSaleXls: Filename will be:', fileName);

        const getInvoiceSaleTimestamp = (inv) => {
            const rawDate = inv?.sale_date || inv?.invoice_date || inv?.created_at || '';
            if (!rawDate) return 0;
            const parsed = new Date(rawDate);
            return Number.isNaN(parsed.getTime()) ? 0 : parsed.getTime();
        };

        const sortBySaleDate = (items) => {
            return [...items].sort((a, b) => getInvoiceSaleTimestamp(a) - getInvoiceSaleTimestamp(b));
        };

        const toQtyNumber = (value) => {
            const parsed = Number(value);
            return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
        };

        const extractSummaryArticleQtyMap = (inv) => {
            const summaryFieldToArticleName = {
                belt: 'Belt',
                shirt: 'Shirt',
                boy_shirt: 'Boy Shirt',
                girl_shirt: 'Girl Shirt',
                hair_band: 'Hair Band',
                hair_belt: 'Hair Belt',
                pant: 'Pant',
                pina: 'Pina',
                pt_socks: 'Pt Socks',
                pt_suit: 'Pt Suit',
                socks: 'Socks',
                tie: 'Tie',
            };

            const map = {};
            Object.entries(summaryFieldToArticleName).forEach(([fieldName, articleName]) => {
                const qty = toQtyNumber(inv?.[fieldName]);
                if (qty > 0) map[articleName] = (map[articleName] || 0) + qty;
            });

            const itemSummary = inv?.item_summary && typeof inv.item_summary === 'object' ? inv.item_summary : {};
            Object.entries(itemSummary).forEach(([articleName, qtyValue]) => {
                const qty = toQtyNumber(qtyValue);
                if (qty > 0) map[articleName] = (map[articleName] || 0) + qty;
            });

            return map;
        };

        const knownArticleColumns = [
            'Belt',
            'Shirt',
            'Boy Shirt',
            'Girl Shirt',
            'Hair Band',
            'Hair Belt',
            'Pant',
            'Pina',
            'Pt Socks',
            'Pt Suit',
            'Socks',
            'Tie',
        ];

        const invoiceArticlesById = new Map();
        paidInvoices.forEach((inv) => {
            const invoiceId = String(inv?.id || '').trim();
            if (!invoiceId) return;
            invoiceArticlesById.set(invoiceId, extractSummaryArticleQtyMap(inv));
        });

// Fetch detailed invoice items for size-level export (Qty + Size columns)
        const invoiceDetailsById = new Map();
        try {
            const detailResults = await resolveInvoiceItemsBatch(paidInvoices);
            paidInvoices.forEach((inv, idx) => {
                const items = Array.isArray(detailResults[idx]) ? detailResults[idx] : [];
                invoiceDetailsById.set(String(inv.id), items);
            });
        } catch (err) {
            console.warn('exportTotalSaleXls: error fetching invoice details', err);
        }

        // Build the allowed article set from the current school's catalog so exports only
        // contain items that belong to the active school.
        const allowedArticleSet = new Set();
        (Array.isArray(state.posItems) ? state.posItems : []).forEach((item) => {
            const itemName = String(item?.name || '').trim();
            const dbField = String(item?.dbField || item?.db_field || '').trim();
            if (itemName) allowedArticleSet.add(normalizeItemKey(itemName));
            if (dbField) allowedArticleSet.add(normalizeItemKey(dbField));
        });

        if (!allowedArticleSet.size && state.activeSchool?.id) {
            try {
                const catalogResp = await fetch(`${API_BASE}/uniform-catalog/${encodeURIComponent(state.activeSchool.id)}`);
                if (catalogResp.ok) {
                    const catalogPayload = await catalogResp.json();
                    const catalogItems = Array.isArray(catalogPayload?.items) ? catalogPayload.items : [];
                    catalogItems.forEach((item) => {
                        const itemName = String(item?.name || item?.item_name || '').trim();
                        const dbField = String(item?.dbField || item?.db_field || '').trim();
                        if (itemName) allowedArticleSet.add(normalizeItemKey(itemName));
                        if (dbField) allowedArticleSet.add(normalizeItemKey(dbField));
                    });
                }
            } catch (err) {
                console.warn('exportTotalSaleXls: Error loading active catalog', err);
            }
        }

        // CRITICAL: Ensure that all sold items in the invoices being exported are added to
        // the allowedArticleSet, so they do not get filtered out by current active catalog logic.
        paidInvoices.forEach((inv) => {
            const invoiceId = String(inv.id);
            const detailedItems = invoiceDetailsById.get(invoiceId) || [];
            detailedItems.forEach(it => {
                const rawName = String(it?.item_name || it?.dress || '').trim();
                if (rawName) allowedArticleSet.add(normalizeItemKey(rawName));
            });
            const summaryMap = invoiceArticlesById.get(invoiceId) || {};
            Object.keys(summaryMap).forEach(name => {
                if (name) allowedArticleSet.add(normalizeItemKey(name));
            });
        });

        const getInvoiceUserLabel = (inv) => {
            const rawUser = String(inv?.created_by_username || inv?.created_by_name || inv?.created_by || '-').trim();
            return formatUserLabel(rawUser);
        };

        const getInvoiceSaleDateLabel = (inv) => {
            const rawDate = inv?.sale_date || inv?.invoice_date || inv?.created_at || '';
            if (!rawDate) return '-';
            const parsed = new Date(rawDate);
            if (!Number.isNaN(parsed.getTime())) {
                return parsed.toLocaleDateString('en-IN');
            }
            return String(rawDate);
        };

        const getInvoiceStudentStandardLabel = (inv) => {
            return String(inv?.student_std || inv?.std || inv?.student_class || '-');
        };

        const buildArticleColumnsForInvoices = (invoices) => {
            // Use a normalized-key map to dedupe similar item names (e.g. "Pt Suit" variants)
            const normMap = new Map();
            knownArticleColumns.forEach((name) => {
                const key = normalizeItemKey(name);
                if (!normMap.has(key)) normMap.set(key, name);
            });

            invoices.forEach((inv) => {
                const invoiceId = String(inv?.id || '').trim();
                const articleQtyMap = invoiceArticlesById.get(invoiceId) || {};
                Object.keys(articleQtyMap).forEach((name) => {
                    const key = normalizeItemKey(name);
                    if (!normMap.has(key)) normMap.set(key, String(name).trim() || name);
                });

                // also include item names found in detailed items
                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                detailedItems.forEach(it => {
                    const raw = String(it?.item_name || it?.dress || '').trim();
                    if (!raw) return;
                    const key = normalizeItemKey(raw);
                    if (!normMap.has(key)) normMap.set(key, raw);
                });
            });

            return Array.from(normMap.values()).sort((a, b) => a.localeCompare(b));
        };

        const cashInvoices = sortBySaleDate(
            paidInvoices.filter(inv => String(inv?.payment_mode || 'cash').toLowerCase() !== 'online')
        );
        const onlineInvoices = sortBySaleDate(
            paidInvoices.filter(inv => String(inv?.payment_mode || '').toLowerCase() === 'online')
        );

        const book = XLSX.utils.book_new();
        let sheetsAdded = 0;

        console.log('exportTotalSaleXls: Building sheets - Cash:', cashInvoices.length, ', Online:', onlineInvoices.length);

        if (cashInvoices.length) {
            let articleColumns = buildArticleColumnsForInvoices(cashInvoices);
            if (allowedArticleSet.size) {
                articleColumns = articleColumns.filter(name => {
                    const lname = normalizeItemKey(name);
                    return allowedArticleSet.has(lname);
                });
                console.log('exportTotalSaleXls: Filtered Cash articleColumns to active catalog:', articleColumns);
            }

            // Build two-row header: top row with article categories (merged), second row with Shipped/Pending/Size labels
            const topHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User'];
            const subHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User'];
            articleColumns.forEach(name => {
                topHeader.push(name, '', '');
                subHeader.push(`${name} Shipped Qty`, `${name} Pending Qty`, `${name} Size`);
            });
            topHeader.push('Total Amount');
            subHeader.push('Total Amount');
            if (isPuneSchool) {
                topHeader.push('Status');
                subHeader.push('Status');
            }
            topHeader.push('Payment Mode');
            subHeader.push('Payment Mode');

            const rows = [topHeader, subHeader];
            let grandTotal = 0;
            const articleShippedTotals = Object.fromEntries(articleColumns.map((name) => [name, 0]));
            const articlePendingTotals = Object.fromEntries(articleColumns.map((name) => [name, 0]));

            const formatSizeAggregate = (itemsForArticle) => {
                const sizeMap = {};
                itemsForArticle.forEach(it => {
                    const size = String(it?.size || '-').trim() || '-';
                    const qty = Number(it?.quantity || it?.qty || 0) || 0;
                    if (!sizeMap[size]) sizeMap[size] = 0;
                    sizeMap[size] += qty;
                });
                const entries = Object.entries(sizeMap).filter(([, q]) => q > 0);
                if (!entries.length) return '-';
                return entries.map(([s]) => s).join(', ');
            };

            cashInvoices.forEach(inv => {
                const amount = Number(inv.total ?? inv.amount ?? 0) || 0;
                grandTotal += amount;
                let invLabel = String(inv.invoice_number || `INV-${inv.id || 'NA'}`);
                if (invLabel.length > 20 && invLabel.includes('-')) invLabel = 'INV-' + invLabel.split('-')[1].toUpperCase();
                const invoiceId = String(inv?.id || '').trim();

                // Use detailed items when available, fallback to summary map
                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                const summaryMap = invoiceArticlesById.get(invoiceId) || {};

                const articleValues = articleColumns.flatMap((name) => {
                    const nameNorm = normalizeItemKey(name);
                    // match items by normalized name against item.item_name or dress
                    const itemsForArticle = detailedItems.filter(it => {
                        const nmRaw = String(it?.item_name || it?.dress || '').trim();
                        const nm = normalizeItemKey(nmRaw);
                        return nm === nameNorm;
                    });

                    let shippedQty = 0;
                    let pendingQty = 0;
                    let sizeLabel = '-';
                    if (itemsForArticle.length) {
                        itemsForArticle.forEach(it => {
                            const { qtyShipped, qtyPending } = getPaperBillDisplayQuantities(it, Number(it?.quantity || 0));
                            shippedQty += qtyShipped;
                            pendingQty += qtyPending;
                        });
                        sizeLabel = formatSizeAggregate(itemsForArticle);
                    } else {
                        // try direct lookup, then normalized-key lookup in summaryMap
                        let totalQty = Number(summaryMap[name] || 0) || 0;
                        if (!totalQty) {
                            for (const k of Object.keys(summaryMap)) {
                                if (normalizeItemKey(k) === nameNorm) {
                                    totalQty = Number(summaryMap[k] || 0) || 0;
                                    break;
                                }
                            }
                        }
                        const isDraft = String(inv.status || '').toLowerCase() === 'draft';
                        if (isDraft) {
                            pendingQty = totalQty;
                            shippedQty = 0;
                        } else {
                            shippedQty = totalQty;
                            pendingQty = 0;
                        }
                    }
                    articleShippedTotals[name] += shippedQty;
                    articlePendingTotals[name] += pendingQty;
                    return [shippedQty, pendingQty, sizeLabel];
                });

                const rowValues = [
                    invLabel,
                    String(inv.student_name || '-'),
                    getInvoiceStudentStandardLabel(inv),
                    getInvoiceSaleDateLabel(inv),
                    getInvoiceUserLabel(inv),
                    ...articleValues,
                    Number(amount.toFixed(2))
                ];
                if (isPuneSchool) {
                    rowValues.push(String(inv.status || 'Paid'));
                }
                rowValues.push('Cash');
                rows.push(rowValues);
            });

            rows.push([]);
            // Totals row: TOTAL, empty cols then totals per article, leave size cols blank
            const totalsRow = ['TOTAL', '', '', '', ''];
            articleColumns.forEach(name => {
                totalsRow.push(Number((articleShippedTotals[name] || 0).toFixed(2)));
                totalsRow.push(Number((articlePendingTotals[name] || 0).toFixed(2)));
                totalsRow.push('');
            });
            totalsRow.push(Number(grandTotal.toFixed(2)));
            if (isPuneSchool) {
                totalsRow.push('');
            }
            totalsRow.push('');
            rows.push(totalsRow);

            const sheet = XLSX.utils.aoa_to_sheet(rows);

            // Create merges for category headers (merge the three subcolumns per article)
            sheet['!merges'] = sheet['!merges'] || [];
            // Merge first five columns vertically
            for (let c = 0; c < 5; c++) {
                sheet['!merges'].push({ s: { r: 0, c }, e: { r: 1, c } });
            }
            // Merge article category cells horizontally (each article spans three cols on top row)
            let startCol = 5;
            articleColumns.forEach(() => {
                sheet['!merges'].push({ s: { r: 0, c: startCol }, e: { r: 0, c: startCol + 2 } });
                startCol += 3;
            });
            // Merge the final columns vertically
            const finalMergeCount = isPuneSchool ? 3 : 2;
            for (let c = startCol; c < startCol + finalMergeCount; c++) {
                sheet['!merges'].push({ s: { r: 0, c }, e: { r: 1, c } });
            }

            // Style header rows: dark top row and lighter subrow, centered, with borders
            const headerRange = XLSX.utils.decode_range(sheet['!ref']);
            for (let r = 0; r <= 1; r++) {
                for (let c = headerRange.s.c; c <= headerRange.e.c; c++) {
                    const cellRef = XLSX.utils.encode_cell({ r, c });
                    sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
                    const alignment = { horizontal: 'center', vertical: 'center' };
                    const border = { top: { style: 'thin', color: { rgb: 'FF000000' } }, bottom: { style: 'thin', color: { rgb: 'FF000000' } }, left: { style: 'thin', color: { rgb: 'FF000000' } }, right: { style: 'thin', color: { rgb: 'FF000000' } } };
                    if (r === 0) {
                        sheet[cellRef].s = {
                            alignment,
                            font: { bold: true, color: { rgb: 'FFFFFFFF' } },
                            fill: { patternType: 'solid', fgColor: { rgb: 'FF1F4E79' } },
                            border,
                        };
                    } else {
                        sheet[cellRef].s = {
                            alignment,
                            font: { bold: true, color: { rgb: 'FF000000' } },
                            fill: { patternType: 'solid', fgColor: { rgb: 'FFB7DDE8' } },
                            border,
                        };
                    }
                }
            }

            // Style data rows and highlight pending items
            const borderThin = {
                top: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                bottom: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                left: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                right: { style: 'thin', color: { rgb: 'FFE0E0E0' } }
            };

            for (let r = 2; r < rows.length; r++) {
                const rowData = rows[r];
                if (!rowData || !rowData[0] || rowData[0] === 'TOTAL' || rowData[0] === '') {
                    if (rowData && rowData[0] === 'TOTAL') {
                        for (let c = 0; c <= headerRange.e.c; c++) {
                            const cellRef = XLSX.utils.encode_cell({ r, c });
                            sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
                            const numRightCols = isPuneSchool ? 3 : 2;
                            sheet[cellRef].s = {
                                font: { bold: true, name: 'Calibri', size: 11 },
                                alignment: { horizontal: c === 0 ? 'center' : (c >= headerRange.e.c - numRightCols + 1 ? 'right' : 'center') },
                                border: {
                                    top: { style: 'thin', color: { rgb: 'FF000000' } },
                                    bottom: { style: 'double', color: { rgb: 'FF000000' } }
                                }
                            };
                        }
                    }
                    continue;
                }

                const inv = cashInvoices[r - 2];
                if (!inv) continue;

                const invoiceId = String(inv?.id || '').trim();
                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                const isInvDraft = String(inv.status || '').toLowerCase() === 'draft';
                const hasPendingItems = detailedItems.some(item => {
                    const raw = item?.is_pending;
                    const inferredPending = raw === true || raw === 1 || String(raw) === '1' || String(raw).toLowerCase() === 'true';
                    const explicitPending = Number(item?.quantity_pending || 0) > 0;
                    return inferredPending || explicitPending;
                });
                const isAnyPending = isInvDraft || hasPendingItems;

                for (let c = 0; c <= headerRange.e.c; c++) {
                    const cellRef = XLSX.utils.encode_cell({ r, c });
                    sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };

                    let cellAlignment = { horizontal: 'center', vertical: 'center' };
                    if (c === 1 || c === 4) {
                        cellAlignment = { horizontal: 'left', vertical: 'center' };
                    } else {
                        const numRightCols = isPuneSchool ? 3 : 2;
                        if (c >= headerRange.e.c - numRightCols + 1) {
                            cellAlignment = { horizontal: 'right', vertical: 'center' };
                        }
                    }

                    const numRightCols = isPuneSchool ? 3 : 2;
                    if (c >= 5 && c < headerRange.e.c - numRightCols + 1) {
                        const colOffset = (c - 5) % 3;
                        if (colOffset === 0 || colOffset === 1) {
                            cellAlignment = { horizontal: 'right', vertical: 'center' };
                        } else {
                            cellAlignment = { horizontal: 'center', vertical: 'center' };
                        }
                    }

                    let cellStyle = {
                        alignment: cellAlignment,
                        border: borderThin,
                        font: { name: 'Calibri', size: 11, color: { rgb: 'FF333333' } }
                    };

                    if (isAnyPending) {
                        let bgColor = 'FFFFF9E6'; 

                        if (c >= 5 && c < headerRange.e.c - numRightCols + 1) {
                            const colIdx = Math.floor((c - 5) / 3);
                            const articleName = articleColumns[colIdx];
                            const articleNorm = normalizeItemKey(articleName);
                            
                            const itemsForArticle = detailedItems.filter(it => {
                                const nmRaw = String(it?.item_name || it?.dress || '').trim();
                                const nm = normalizeItemKey(nmRaw);
                                return nm === articleNorm;
                            });
                            const isThisArticlePending = itemsForArticle.some(it => {
                                const { qtyPending } = getPaperBillDisplayQuantities(it, Number(it?.quantity || 0));
                                return qtyPending > 0;
                            });

                            if (isThisArticlePending) {
                                bgColor = 'FFFFE599'; 
                            }
                        }

                        cellStyle.fill = { patternType: 'solid', fgColor: { rgb: bgColor } };
                        cellStyle.font.color = { rgb: 'FF7F6000' };
                        cellStyle.font.bold = true;
                    }

                    sheet[cellRef].s = cellStyle;
                }
            }

            // Set reasonable column widths
            sheet['!cols'] = Array(headerRange.e.c - headerRange.s.c + 1).fill({ wch: 14 });

            XLSX.utils.book_append_sheet(book, sheet, 'Cash Sales');
            sheetsAdded++;
        }

        if (onlineInvoices.length) {
            let articleColumns = buildArticleColumnsForInvoices(onlineInvoices);
            if (allowedArticleSet.size) {
                articleColumns = articleColumns.filter(name => {
                    const lname = normalizeItemKey(name);
                    return allowedArticleSet.has(lname);
                });
                console.log('exportTotalSaleXls: Filtered Online articleColumns to active catalog:', articleColumns);
            }
            // Build header with three columns per article: Shipped Qty, Pending Qty, and Size
            const topHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User'];
            const subHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User'];
            articleColumns.forEach(name => {
                topHeader.push(name, '', '');
                subHeader.push(`${name} Shipped Qty`, `${name} Pending Qty`, `${name} Size`);
            });
            topHeader.push('Total Amount');
            subHeader.push('Total Amount');
            if (isPuneSchool) {
                topHeader.push('Status');
                subHeader.push('Status');
            }
            topHeader.push('Payment Mode', 'UTR No.');
            subHeader.push('Payment Mode', 'UTR No.');

            const rows = [topHeader, subHeader];
            let grandTotal = 0;
            const articleShippedTotals = Object.fromEntries(articleColumns.map((name) => [name, 0]));
            const articlePendingTotals = Object.fromEntries(articleColumns.map((name) => [name, 0]));

            const formatSizeAggregate = (itemsForArticle) => {
                const sizeMap = {};
                itemsForArticle.forEach(it => {
                    const size = String(it?.size || '-').trim() || '-';
                    const qty = Number(it?.quantity || it?.qty || 0) || 0;
                    if (!sizeMap[size]) sizeMap[size] = 0;
                    sizeMap[size] += qty;
                });
                const entries = Object.entries(sizeMap).filter(([, q]) => q > 0);
                if (!entries.length) return '-';
                return entries.map(([s]) => s).join(', ');
            };

            onlineInvoices.forEach(inv => {
                const amount = Number(inv.total ?? inv.amount ?? 0) || 0;
                grandTotal += amount;
                let invLabel = String(inv.invoice_number || `INV-${inv.id || 'NA'}`);
                if (invLabel.length > 20 && invLabel.includes('-')) invLabel = 'INV-' + invLabel.split('-')[1].toUpperCase();
                const invoiceId = String(inv?.id || '').trim();

                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                const summaryMap = invoiceArticlesById.get(invoiceId) || {};

                const articleValues = articleColumns.flatMap((name) => {
                    const nameNorm = normalizeItemKey(name);
                    const itemsForArticle = detailedItems.filter(it => {
                        const nmRaw = String(it?.item_name || it?.dress || '').trim();
                        const nm = normalizeItemKey(nmRaw);
                        return nm === nameNorm;
                    });

                    let shippedQty = 0;
                    let pendingQty = 0;
                    let sizeLabel = '-';
                    if (itemsForArticle.length) {
                        itemsForArticle.forEach(it => {
                            const { qtyShipped, qtyPending } = getPaperBillDisplayQuantities(it, Number(it?.quantity || 0));
                            shippedQty += qtyShipped;
                            pendingQty += qtyPending;
                        });
                        sizeLabel = formatSizeAggregate(itemsForArticle);
                    } else {
                        let totalQty = Number(summaryMap[name] || 0) || 0;
                        if (!totalQty) {
                            for (const k of Object.keys(summaryMap)) {
                                if (normalizeItemKey(k) === nameNorm) {
                                    totalQty = Number(summaryMap[k] || 0) || 0;
                                    break;
                                }
                            }
                        }
                        const isDraft = String(inv.status || '').toLowerCase() === 'draft';
                        if (isDraft) {
                            pendingQty = totalQty;
                            shippedQty = 0;
                        } else {
                            shippedQty = totalQty;
                            pendingQty = 0;
                        }
                    }
                    articleShippedTotals[name] += shippedQty;
                    articlePendingTotals[name] += pendingQty;
                    return [shippedQty, pendingQty, sizeLabel];
                });

                const rowValues = [
                    invLabel,
                    String(inv.student_name || '-'),
                    getInvoiceStudentStandardLabel(inv),
                    getInvoiceSaleDateLabel(inv),
                    getInvoiceUserLabel(inv),
                    ...articleValues,
                    Number(amount.toFixed(2))
                ];
                if (isPuneSchool) {
                    rowValues.push(String(inv.status || 'Paid'));
                }
                rowValues.push('Online', String(inv.utr_no || '-'));
                rows.push(rowValues);
            });

            rows.push([]);
            const totalsRow = ['TOTAL', '', '', '', ''];
            articleColumns.forEach(name => {
                totalsRow.push(Number((articleShippedTotals[name] || 0).toFixed(2)));
                totalsRow.push(Number((articlePendingTotals[name] || 0).toFixed(2)));
                totalsRow.push('');
            });
            totalsRow.push(Number(grandTotal.toFixed(2)));
            if (isPuneSchool) {
                totalsRow.push('');
            }
            totalsRow.push('', '');
            rows.push(totalsRow);

            const sheet = XLSX.utils.aoa_to_sheet(rows);
            sheet['!merges'] = sheet['!merges'] || [];
            for (let c = 0; c < 5; c++) {
                sheet['!merges'].push({ s: { r: 0, c }, e: { r: 1, c } });
            }
            let startCol2 = 5;
            articleColumns.forEach(() => {
                sheet['!merges'].push({ s: { r: 0, c: startCol2 }, e: { r: 0, c: startCol2 + 2 } });
                startCol2 += 3;
            });
            const finalMergeCount2 = isPuneSchool ? 4 : 3;
            for (let c = startCol2; c < startCol2 + finalMergeCount2; c++) {
                sheet['!merges'].push({ s: { r: 0, c }, e: { r: 1, c } });
            }
            const headerRange2 = XLSX.utils.decode_range(sheet['!ref']);
            for (let r = 0; r <= 1; r++) {
                for (let c = headerRange2.s.c; c <= headerRange2.e.c; c++) {
                    const cellRef = XLSX.utils.encode_cell({ r, c });
                    sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
                    const alignment = { horizontal: 'center', vertical: 'center' };
                    const border = { top: { style: 'thin', color: { rgb: 'FF000000' } }, bottom: { style: 'thin', color: { rgb: 'FF000000' } }, left: { style: 'thin', color: { rgb: 'FF000000' } }, right: { style: 'thin', color: { rgb: 'FF000000' } } };
                    if (r === 0) {
                        sheet[cellRef].s = {
                            alignment,
                            font: { bold: true, color: { rgb: 'FFFFFFFF' } },
                            fill: { patternType: 'solid', fgColor: { rgb: 'FF1F4E79' } },
                            border,
                        };
                    } else {
                        sheet[cellRef].s = {
                            alignment,
                            font: { bold: true, color: { rgb: 'FF000000' } },
                            fill: { patternType: 'solid', fgColor: { rgb: 'FFB7DDE8' } },
                            border,
                        };
                    }
                }
            }
            // Style data rows and highlight pending items
            const borderThin = {
                top: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                bottom: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                left: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                right: { style: 'thin', color: { rgb: 'FFE0E0E0' } }
            };

            for (let r = 2; r < rows.length; r++) {
                const rowData = rows[r];
                if (!rowData || !rowData[0] || rowData[0] === 'TOTAL' || rowData[0] === '') {
                    if (rowData && rowData[0] === 'TOTAL') {
                        for (let c = 0; c <= headerRange2.e.c; c++) {
                            const cellRef = XLSX.utils.encode_cell({ r, c });
                            sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
                            const numRightCols = isPuneSchool ? 4 : 3;
                            sheet[cellRef].s = {
                                font: { bold: true, name: 'Calibri', size: 11 },
                                alignment: { horizontal: c === 0 ? 'center' : (c >= headerRange2.e.c - numRightCols + 1 ? 'right' : 'center') },
                                border: {
                                    top: { style: 'thin', color: { rgb: 'FF000000' } },
                                    bottom: { style: 'double', color: { rgb: 'FF000000' } }
                                }
                            };
                        }
                    }
                    continue;
                }

                const inv = onlineInvoices[r - 2];
                if (!inv) continue;

                const invoiceId = String(inv?.id || '').trim();
                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                const isInvDraft = String(inv.status || '').toLowerCase() === 'draft';
                const hasPendingItems = detailedItems.some(item => {
                    const raw = item?.is_pending;
                    const inferredPending = raw === true || raw === 1 || String(raw) === '1' || String(raw).toLowerCase() === 'true';
                    const explicitPending = Number(item?.quantity_pending || 0) > 0;
                    return inferredPending || explicitPending;
                });
                const isAnyPending = isInvDraft || hasPendingItems;

                for (let c = 0; c <= headerRange2.e.c; c++) {
                    const cellRef = XLSX.utils.encode_cell({ r, c });
                    sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };

                    let cellAlignment = { horizontal: 'center', vertical: 'center' };
                    if (c === 1 || c === 4) {
                        cellAlignment = { horizontal: 'left', vertical: 'center' };
                    } else {
                        const numRightCols = isPuneSchool ? 4 : 3;
                        if (c >= headerRange2.e.c - numRightCols + 1) {
                            cellAlignment = { horizontal: 'right', vertical: 'center' };
                        }
                    }

                    const numRightCols = isPuneSchool ? 4 : 3;
                    if (c >= 5 && c < headerRange2.e.c - numRightCols + 1) {
                        const colOffset = (c - 5) % 3;
                        if (colOffset === 0 || colOffset === 1) {
                            cellAlignment = { horizontal: 'right', vertical: 'center' };
                        } else {
                            cellAlignment = { horizontal: 'center', vertical: 'center' };
                        }
                    }

                    let cellStyle = {
                        alignment: cellAlignment,
                        border: borderThin,
                        font: { name: 'Calibri', size: 11, color: { rgb: 'FF333333' } }
                    };

                    if (isAnyPending) {
                        let bgColor = 'FFFFF9E6'; 

                        if (c >= 5 && c < headerRange2.e.c - numRightCols + 1) {
                            const colIdx = Math.floor((c - 5) / 3);
                            const articleName = articleColumns[colIdx];
                            const articleNorm = normalizeItemKey(articleName);
                            
                            const itemsForArticle = detailedItems.filter(it => {
                                const nmRaw = String(it?.item_name || it?.dress || '').trim();
                                const nm = normalizeItemKey(nmRaw);
                                return nm === articleNorm;
                            });
                            const isThisArticlePending = itemsForArticle.some(it => {
                                const { qtyPending } = getPaperBillDisplayQuantities(it, Number(it?.quantity || 0));
                                return qtyPending > 0;
                            });

                            if (isThisArticlePending) {
                                bgColor = 'FFFFE599'; 
                            }
                        }

                        cellStyle.fill = { patternType: 'solid', fgColor: { rgb: bgColor } };
                        cellStyle.font.color = { rgb: 'FF7F6000' };
                        cellStyle.font.bold = true;
                    }

                    sheet[cellRef].s = cellStyle;
                }
            }

            sheet['!cols'] = Array(headerRange2.e.c - headerRange2.s.c + 1).fill({ wch: 14 });

            XLSX.utils.book_append_sheet(book, sheet, 'Online Sales');
            sheetsAdded++;
        }

        if (sheetsAdded === 0) {
            showToast('No invoices to export.', 'error');
            console.error('exportTotalSaleXls: No sheets added');
            return;
        }

        // Prepend Revenue Summary sheet (Total, Cash, and Online breakdown)
        const cashRev = cashInvoices.reduce((s, inv) => s + (Number(inv?.total ?? inv?.amount ?? 0) || 0), 0);
        const onlineRev = onlineInvoices.reduce((s, inv) => s + (Number(inv?.total ?? inv?.amount ?? 0) || 0), 0);
        const summaryRows = [
            ['REVENUE SUMMARY', state.activeSchool?.name || 'School', isDateFiltered ? `Date: ${targetDate}` : (state.invoiceDateFilter ? `Up to: ${state.invoiceDateFilter}` : 'All Dates')],
            [],
            ['Payment Mode', 'Bill Count', 'Total Revenue (INR)'],
            ['Cash', cashInvoices.length, Number(cashRev.toFixed(2))],
            ['Online', onlineInvoices.length, Number(onlineRev.toFixed(2))],
            ['TOTAL REVENUE', cashInvoices.length + onlineInvoices.length, Number((cashRev + onlineRev).toFixed(2))],
        ];
        const summarySheet = XLSX.utils.aoa_to_sheet(summaryRows);
        summarySheet['!cols'] = [{ wch: 24 }, { wch: 18 }, { wch: 22 }];
        const reorderedBook = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(reorderedBook, summarySheet, 'Revenue Summary');
        book.SheetNames.forEach(name => {
            XLSX.utils.book_append_sheet(reorderedBook, book.Sheets[name], name);
        });
        sheetsAdded++;

        console.log('exportTotalSaleXls: Calling XLSX.writeFile with', sheetsAdded, 'sheet(s)');
        XLSX.writeFile(reorderedBook, fileName, { bookType: 'xlsx', cellStyles: true });

        console.log('exportTotalSaleXls: XLSX.writeFile completed successfully');
        showToast(`Sales exported successfully in one file with ${sheetsAdded} sheet${sheetsAdded > 1 ? 's' : ''}.`);

    } catch (err) {
        console.error('exportTotalSaleXls: Error in export process', err);
        showToast('Export error: ' + (err?.message || 'Unknown error'), 'error');
    }
}

async function exportDraftSaleXls(onlyToday = false) {
    try {
        if (typeof XLSX === 'undefined') {
            showToast('XLS export library not loaded.', 'error');
            console.error('exportDraftSaleXls: XLSX library not found');
            return;
        }

        if (!state.activeSchool?.id) {
            showToast('Select a school first.', 'error');
            console.error('exportDraftSaleXls: No active school');
            return;
        }

        console.log('exportDraftSaleXls: Starting for school', state.activeSchool?.id, 'onlyToday:', onlyToday);
        showToast(onlyToday ? "Preparing today's draft export..." : "Preparing draft export...", 'info');

        let invoiceSource = Array.isArray(state.invoices) ? [...state.invoices] : [];

        try {
            const response = await fetch(`${API_BASE}/invoices/school/${encodeURIComponent(state.activeSchool.id)}`);
            if (response.ok) {
                const payload = await response.json();
                if (Array.isArray(payload?.data)) {
                    invoiceSource = payload.data;
                }
            } else {
                console.warn('exportDraftSaleXls: Invoice list request failed, using cached invoices instead', response.status);
            }
        } catch (error) {
            console.warn('exportDraftSaleXls: Falling back to cached invoice list for export', error);
        }

        console.log('exportDraftSaleXls: Total invoices fetched:', invoiceSource.length);

        const isToday = (inv) => {
            const rawDate = inv?.sale_date || inv?.invoice_date || inv?.created_at || '';
            if (!rawDate) return false;
            const date = new Date(rawDate);
            if (isNaN(date.getTime())) return false;
            const today = new Date();
            return date.getDate() === today.getDate() &&
                   date.getMonth() === today.getMonth() &&
                   date.getFullYear() === today.getFullYear();
        };

        let draftInvoices = invoiceSource.filter(inv =>
            String(inv?.status || '').trim().toLowerCase() === 'draft'
        );

        if (onlyToday) {
            draftInvoices = draftInvoices.filter(inv => isToday(inv));
        }

        console.log('exportDraftSaleXls: Draft invoices for export:', draftInvoices.length);

        if (!draftInvoices.length) {
            showToast(onlyToday ? "No draft invoices found for today to export." : "No draft invoices found to export.", 'warning');
            console.error('exportDraftSaleXls: No draft invoices found');
            return;
        }

        console.log('exportDraftSaleXls: Processing export logic...');
        const schoolName = String(state.activeSchool?.name || 'School').replace(/[^a-z0-9]+/gi, '_');
        const dateText = new Date().toISOString().slice(0, 10);
        const fileName = onlyToday 
            ? `${schoolName}_today_drafts_${dateText}.xlsx`
            : `${schoolName}_draft_sale_${dateText}.xlsx`;
        console.log('exportDraftSaleXls: Filename will be:', fileName);

        const getInvoiceSaleTimestamp = (inv) => {
            const rawDate = inv?.sale_date || inv?.invoice_date || inv?.created_at || '';
            if (!rawDate) return 0;
            const parsed = new Date(rawDate);
            return Number.isNaN(parsed.getTime()) ? 0 : parsed.getTime();
        };

        const sortBySaleDate = (items) => {
            return [...items].sort((a, b) => getInvoiceSaleTimestamp(a) - getInvoiceSaleTimestamp(b));
        };

        const toQtyNumber = (value) => {
            const parsed = Number(value);
            return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
        };

        const extractSummaryArticleQtyMap = (inv) => {
            const summaryFieldToArticleName = {
                belt: 'Belt',
                shirt: 'Shirt',
                boy_shirt: 'Boy Shirt',
                girl_shirt: 'Girl Shirt',
                hair_band: 'Hair Band',
                hair_belt: 'Hair Belt',
                pant: 'Pant',
                pina: 'Pina',
                pt_socks: 'Pt Socks',
                pt_suit: 'Pt Suit',
                socks: 'Socks',
                tie: 'Tie',
            };

            const map = {};
            Object.entries(summaryFieldToArticleName).forEach(([fieldName, articleName]) => {
                const qty = toQtyNumber(inv?.[fieldName]);
                if (qty > 0) map[articleName] = (map[articleName] || 0) + qty;
            });

            const itemSummary = inv?.item_summary && typeof inv.item_summary === 'object' ? inv.item_summary : {};
            Object.entries(itemSummary).forEach(([articleName, qtyValue]) => {
                const qty = toQtyNumber(qtyValue);
                if (qty > 0) map[articleName] = (map[articleName] || 0) + qty;
            });

            return map;
        };

        const knownArticleColumns = [
            'Belt',
            'Shirt',
            'Boy Shirt',
            'Girl Shirt',
            'Hair Band',
            'Hair Belt',
            'Pant',
            'Pina',
            'Pt Socks',
            'Pt Suit',
            'Socks',
            'Tie',
        ];

        const invoiceArticlesById = new Map();
        draftInvoices.forEach((inv) => {
            const invoiceId = String(inv?.id || '').trim();
            if (!invoiceId) return;
            invoiceArticlesById.set(invoiceId, extractSummaryArticleQtyMap(inv));
        });

        // Fetch detailed invoice items for size-level export (Qty + Size columns)
        const invoiceDetailsById = new Map();
        try {
            const detailResults = await resolveInvoiceItemsBatch(draftInvoices);
            draftInvoices.forEach((inv, idx) => {
                const items = Array.isArray(detailResults[idx]) ? detailResults[idx] : [];
                invoiceDetailsById.set(String(inv.id), items);
            });
        } catch (err) {
            console.warn('exportDraftSaleXls: error fetching invoice details', err);
        }

        // Build the allowed article set from the current school's catalog so exports only
        // contain items that belong to the active school.
        const allowedArticleSet = new Set();
        (Array.isArray(state.posItems) ? state.posItems : []).forEach((item) => {
            const itemName = String(item?.name || '').trim();
            const dbField = String(item?.dbField || item?.db_field || '').trim();
            if (itemName) allowedArticleSet.add(normalizeItemKey(itemName));
            if (dbField) allowedArticleSet.add(normalizeItemKey(dbField));
        });

        if (!allowedArticleSet.size && state.activeSchool?.id) {
            try {
                const catalogResp = await fetch(`${API_BASE}/uniform-catalog/${encodeURIComponent(state.activeSchool.id)}`);
                if (catalogResp.ok) {
                    const catalogPayload = await catalogResp.json();
                    const catalogItems = Array.isArray(catalogPayload?.items) ? catalogPayload.items : [];
                    catalogItems.forEach((item) => {
                        const itemName = String(item?.name || item?.item_name || '').trim();
                        const dbField = String(item?.dbField || item?.db_field || '').trim();
                        if (itemName) allowedArticleSet.add(normalizeItemKey(itemName));
                        if (dbField) allowedArticleSet.add(normalizeItemKey(dbField));
                    });
                }
            } catch (err) {
                console.warn('exportDraftSaleXls: Error loading active catalog', err);
            }
        }

        // CRITICAL: Ensure that all sold items in the invoices being exported are added to
        // the allowedArticleSet, so they do not get filtered out by current active catalog logic.
        draftInvoices.forEach((inv) => {
            const invoiceId = String(inv.id);
            const detailedItems = invoiceDetailsById.get(invoiceId) || [];
            detailedItems.forEach(it => {
                const rawName = String(it?.item_name || it?.dress || '').trim();
                if (rawName) allowedArticleSet.add(normalizeItemKey(rawName));
            });
            const summaryMap = invoiceArticlesById.get(invoiceId) || {};
            Object.keys(summaryMap).forEach(name => {
                if (name) allowedArticleSet.add(normalizeItemKey(name));
            });
        });

        const getInvoiceUserLabel = (inv) => {
            const rawUser = String(inv?.created_by_username || inv?.created_by_name || inv?.created_by || '-').trim();
            return formatUserLabel(rawUser);
        };

        const getInvoiceSaleDateLabel = (inv) => {
            const rawDate = inv?.sale_date || inv?.invoice_date || inv?.created_at || '';
            if (!rawDate) return '-';
            const parsed = new Date(rawDate);
            if (!Number.isNaN(parsed.getTime())) {
                return parsed.toLocaleDateString('en-IN');
            }
            return String(rawDate);
        };

        const getInvoiceStudentStandardLabel = (inv) => {
            return String(inv?.student_std || inv?.std || inv?.student_class || '-');
        };

        const buildArticleColumnsForInvoices = (invoices) => {
            // Use a normalized-key map to dedupe similar item names (e.g. "Pt Suit" variants)
            const normMap = new Map();
            knownArticleColumns.forEach((name) => {
                const key = normalizeItemKey(name);
                if (!normMap.has(key)) normMap.set(key, name);
            });

            invoices.forEach((inv) => {
                const invoiceId = String(inv?.id || '').trim();
                const articleQtyMap = invoiceArticlesById.get(invoiceId) || {};
                Object.keys(articleQtyMap).forEach((name) => {
                    const key = normalizeItemKey(name);
                    if (!normMap.has(key)) normMap.set(key, String(name).trim() || name);
                });

                // also include item names found in detailed items
                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                detailedItems.forEach(it => {
                    const raw = String(it?.item_name || it?.dress || '').trim();
                    if (!raw) return;
                    const key = normalizeItemKey(raw);
                    if (!normMap.has(key)) normMap.set(key, raw);
                });
            });

            return Array.from(normMap.values()).sort((a, b) => a.localeCompare(b));
        };

        const cashInvoices = sortBySaleDate(
            draftInvoices.filter(inv => String(inv?.payment_mode || 'cash').toLowerCase() !== 'online')
        );
        const onlineInvoices = sortBySaleDate(
            draftInvoices.filter(inv => String(inv?.payment_mode || '').toLowerCase() === 'online')
        );

        const book = XLSX.utils.book_new();
        let sheetsAdded = 0;

        console.log('exportDraftSaleXls: Building sheets - Cash:', cashInvoices.length, ', Online:', onlineInvoices.length);

        const formatSizeAggregate = (itemsForArticle) => {
            const sizeMap = {};
            itemsForArticle.forEach(it => {
                const size = String(it?.size || '-').trim() || '-';
                const qty = Number(it?.quantity || it?.qty || 0) || 0;
                if (!sizeMap[size]) sizeMap[size] = 0;
                sizeMap[size] += qty;
            });
            const entries = Object.entries(sizeMap).filter(([, q]) => q > 0);
            if (!entries.length) return '-';
            return entries.map(([s]) => s).join(', ');
        };

        if (cashInvoices.length) {
            let articleColumns = buildArticleColumnsForInvoices(cashInvoices);
            if (allowedArticleSet.size) {
                articleColumns = articleColumns.filter(name => {
                    const lname = normalizeItemKey(name);
                    return allowedArticleSet.has(lname);
                });
                console.log('exportDraftSaleXls: Filtered Cash articleColumns to active catalog:', articleColumns);
            }

            // Build two-row header: top row with article categories (merged), second row with Shipped/Pending/Size labels
            const topHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User'];
            const subHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User'];
            articleColumns.forEach(name => {
                topHeader.push(name, '', '');
                subHeader.push(`${name} Shipped Qty`, `${name} Pending Qty`, `${name} Size`);
            });
            topHeader.push('Total Amount', 'Status', 'Payment Mode');
            subHeader.push('Total Amount', 'Status', 'Payment Mode');

            const rows = [topHeader, subHeader];
            let grandTotal = 0;
            const articleShippedTotals = Object.fromEntries(articleColumns.map((name) => [name, 0]));
            const articlePendingTotals = Object.fromEntries(articleColumns.map((name) => [name, 0]));

            cashInvoices.forEach(inv => {
                const amount = Number(inv.total ?? inv.amount ?? 0) || 0;
                grandTotal += amount;
                let invLabel = String(inv.invoice_number || `INV-${inv.id || 'NA'}`);
                if (invLabel.length > 20 && invLabel.includes('-')) invLabel = 'INV-' + invLabel.split('-')[1].toUpperCase();
                const invoiceId = String(inv?.id || '').trim();

                // Use detailed items when available, fallback to summary map
                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                const summaryMap = invoiceArticlesById.get(invoiceId) || {};

                const articleValues = articleColumns.flatMap((name) => {
                    const nameNorm = normalizeItemKey(name);
                    // match items by normalized name against item.item_name or dress
                    const itemsForArticle = detailedItems.filter(it => {
                        const nmRaw = String(it?.item_name || it?.dress || '').trim();
                        const nm = normalizeItemKey(nmRaw);
                        return nm === nameNorm;
                    });

                    let shippedQty = 0;
                    let pendingQty = 0;
                    let sizeLabel = '-';
                    if (itemsForArticle.length) {
                        itemsForArticle.forEach(it => {
                            const { qtyShipped, qtyPending } = getPaperBillDisplayQuantities(it, Number(it?.quantity || 0));
                            shippedQty += qtyShipped;
                            pendingQty += qtyPending;
                        });
                        sizeLabel = formatSizeAggregate(itemsForArticle);
                    } else {
                        // try direct lookup, then normalized-key lookup in summaryMap
                        let totalQty = Number(summaryMap[name] || 0) || 0;
                        if (!totalQty) {
                            for (const k of Object.keys(summaryMap)) {
                                if (normalizeItemKey(k) === nameNorm) {
                                    totalQty = Number(summaryMap[k] || 0) || 0;
                                    break;
                                }
                            }
                        }
                        const isDraft = String(inv.status || '').toLowerCase() === 'draft';
                        if (isDraft) {
                            pendingQty = totalQty;
                            shippedQty = 0;
                        } else {
                            shippedQty = totalQty;
                            pendingQty = 0;
                        }
                    }
                    articleShippedTotals[name] += shippedQty;
                    articlePendingTotals[name] += pendingQty;
                    return [shippedQty, pendingQty, sizeLabel];
                });

                rows.push([
                    invLabel,
                    String(inv.student_name || '-'),
                    getInvoiceStudentStandardLabel(inv),
                    getInvoiceSaleDateLabel(inv),
                    getInvoiceUserLabel(inv),
                    ...articleValues,
                    Number(amount.toFixed(2)),
                    String(inv.status || 'Draft'),
                    'Cash',
                ]);
            });

            rows.push([]);
            // Totals row: TOTAL, empty cols then totals per article, leave size cols blank
            const totalsRow = ['TOTAL', '', '', '', ''];
            articleColumns.forEach(name => {
                totalsRow.push(Number((articleShippedTotals[name] || 0).toFixed(2)));
                totalsRow.push(Number((articlePendingTotals[name] || 0).toFixed(2)));
                totalsRow.push('');
            });
            totalsRow.push(Number(grandTotal.toFixed(2)), '', '');
            rows.push(totalsRow);

            const sheet = XLSX.utils.aoa_to_sheet(rows);

            // Create merges for category headers (merge the three subcolumns per article)
            sheet['!merges'] = sheet['!merges'] || [];
            // Merge first five columns vertically
            for (let c = 0; c < 5; c++) {
                sheet['!merges'].push({ s: { r: 0, c }, e: { r: 1, c } });
            }
            // Merge article category cells horizontally (each article spans three cols on top row)
            let startCol = 5;
            articleColumns.forEach(() => {
                sheet['!merges'].push({ s: { r: 0, c: startCol }, e: { r: 0, c: startCol + 2 } });
                startCol += 3;
            });
            // Merge the final three columns vertically
            for (let c = startCol; c < startCol + 3; c++) {
                sheet['!merges'].push({ s: { r: 0, c }, e: { r: 1, c } });
            }

            // Style header rows: dark top row and lighter subrow, centered, with borders
            const headerRange = XLSX.utils.decode_range(sheet['!ref']);
            for (let r = 0; r <= 1; r++) {
                for (let c = headerRange.s.c; c <= headerRange.e.c; c++) {
                    const cellRef = XLSX.utils.encode_cell({ r, c });
                    sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
                    const alignment = { horizontal: 'center', vertical: 'center' };
                    const border = { top: { style: 'thin', color: { rgb: 'FF000000' } }, bottom: { style: 'thin', color: { rgb: 'FF000000' } }, left: { style: 'thin', color: { rgb: 'FF000000' } }, right: { style: 'thin', color: { rgb: 'FF000000' } } };
                    if (r === 0) {
                        sheet[cellRef].s = {
                            alignment,
                            font: { bold: true, color: { rgb: 'FFFFFFFF' } },
                            fill: { patternType: 'solid', fgColor: { rgb: 'FF1F4E79' } },
                            border,
                        };
                    } else {
                        sheet[cellRef].s = {
                            alignment,
                            font: { bold: true, color: { rgb: 'FF000000' } },
                            fill: { patternType: 'solid', fgColor: { rgb: 'FFB7DDE8' } },
                            border,
                        };
                    }
                }
            }

            // Style data rows and highlight pending items
            const borderThin = {
                top: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                bottom: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                left: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                right: { style: 'thin', color: { rgb: 'FFE0E0E0' } }
            };

            for (let r = 2; r < rows.length; r++) {
                const rowData = rows[r];
                if (!rowData || !rowData[0] || rowData[0] === 'TOTAL' || rowData[0] === '') {
                    if (rowData && rowData[0] === 'TOTAL') {
                        for (let c = 0; c <= headerRange.e.c; c++) {
                            const cellRef = XLSX.utils.encode_cell({ r, c });
                            sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
                            sheet[cellRef].s = {
                                font: { bold: true, name: 'Calibri', size: 11 },
                                alignment: { horizontal: c === 0 ? 'center' : (c === headerRange.e.c || c === headerRange.e.c - 1 || c === headerRange.e.c - 2 ? 'right' : 'center') },
                                border: {
                                    top: { style: 'thin', color: { rgb: 'FF000000' } },
                                    bottom: { style: 'double', color: { rgb: 'FF000000' } }
                                }
                            };
                        }
                    }
                    continue;
                }

                const inv = cashInvoices[r - 2];
                if (!inv) continue;

                const invoiceId = String(inv?.id || '').trim();
                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                const isInvDraft = String(inv.status || '').toLowerCase() === 'draft';
                const hasPendingItems = detailedItems.some(item => {
                    const raw = item?.is_pending;
                    const inferredPending = raw === true || raw === 1 || String(raw) === '1' || String(raw).toLowerCase() === 'true';
                    const explicitPending = Number(item?.quantity_pending || 0) > 0;
                    return inferredPending || explicitPending;
                });
                const isAnyPending = isInvDraft || hasPendingItems;

                for (let c = 0; c <= headerRange.e.c; c++) {
                    const cellRef = XLSX.utils.encode_cell({ r, c });
                    sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };

                    let cellAlignment = { horizontal: 'center', vertical: 'center' };
                    if (c === 1 || c === 4) {
                        cellAlignment = { horizontal: 'left', vertical: 'center' };
                    } else if (c === headerRange.e.c || c === headerRange.e.c - 1 || c === headerRange.e.c - 2) {
                        cellAlignment = { horizontal: 'right', vertical: 'center' };
                    }

                    if (c >= 5 && c < headerRange.e.c - 3) {
                        const colOffset = (c - 5) % 3;
                        if (colOffset === 0 || colOffset === 1) {
                            cellAlignment = { horizontal: 'right', vertical: 'center' };
                        } else {
                            cellAlignment = { horizontal: 'center', vertical: 'center' };
                        }
                    }

                    let cellStyle = {
                        alignment: cellAlignment,
                        border: borderThin,
                        font: { name: 'Calibri', size: 11, color: { rgb: 'FF333333' } }
                    };

                    if (isAnyPending) {
                        let bgColor = 'FFFFF9E6'; 

                        if (c >= 5 && c < headerRange.e.c - 3) {
                            const colIdx = Math.floor((c - 5) / 3);
                            const articleName = articleColumns[colIdx];
                            const articleNorm = normalizeItemKey(articleName);
                            
                            const itemsForArticle = detailedItems.filter(it => {
                                const nmRaw = String(it?.item_name || it?.dress || '').trim();
                                const nm = normalizeItemKey(nmRaw);
                                return nm === articleNorm;
                            });
                            const isThisArticlePending = itemsForArticle.some(it => {
                                const { qtyPending } = getPaperBillDisplayQuantities(it, Number(it?.quantity || 0));
                                return qtyPending > 0;
                            });

                            if (isThisArticlePending) {
                                bgColor = 'FFFFE599'; 
                            }
                        }

                        cellStyle.fill = { patternType: 'solid', fgColor: { rgb: bgColor } };
                        cellStyle.font.color = { rgb: 'FF7F6000' };
                        cellStyle.font.bold = true;
                    }

                    sheet[cellRef].s = cellStyle;
                }
            }

            // Set reasonable column widths
            sheet['!cols'] = Array(headerRange.e.c - headerRange.s.c + 1).fill({ wch: 14 });

            XLSX.utils.book_append_sheet(book, sheet, 'Draft Cash Sales');
            sheetsAdded++;
        }

        if (onlineInvoices.length) {
            let articleColumns = buildArticleColumnsForInvoices(onlineInvoices);
            if (allowedArticleSet.size) {
                articleColumns = articleColumns.filter(name => {
                    const lname = normalizeItemKey(name);
                    return allowedArticleSet.has(lname);
                });
                console.log('exportDraftSaleXls: Filtered Online articleColumns to active catalog:', articleColumns);
            }

            // Build header with three columns per article: Shipped Qty, Pending Qty, and Size
            const topHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User'];
            const subHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User'];
            articleColumns.forEach(name => {
                topHeader.push(name, '', '');
                subHeader.push(`${name} Shipped Qty`, `${name} Pending Qty`, `${name} Size`);
            });
            topHeader.push('Total Amount', 'Status', 'Payment Mode', 'UTR No.');
            subHeader.push('Total Amount', 'Status', 'Payment Mode', 'UTR No.');

            const rows = [topHeader, subHeader];
            let grandTotal = 0;
            const articleShippedTotals = Object.fromEntries(articleColumns.map((name) => [name, 0]));
            const articlePendingTotals = Object.fromEntries(articleColumns.map((name) => [name, 0]));

            onlineInvoices.forEach(inv => {
                const amount = Number(inv.total ?? inv.amount ?? 0) || 0;
                grandTotal += amount;
                let invLabel = String(inv.invoice_number || `INV-${inv.id || 'NA'}`);
                if (invLabel.length > 20 && invLabel.includes('-')) invLabel = 'INV-' + invLabel.split('-')[1].toUpperCase();
                const invoiceId = String(inv?.id || '').trim();

                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                const summaryMap = invoiceArticlesById.get(invoiceId) || {};

                const articleValues = articleColumns.flatMap((name) => {
                    const nameNorm = normalizeItemKey(name);
                    const itemsForArticle = detailedItems.filter(it => {
                        const nmRaw = String(it?.item_name || it?.dress || '').trim();
                        const nm = normalizeItemKey(nmRaw);
                        return nm === nameNorm;
                    });

                    let shippedQty = 0;
                    let pendingQty = 0;
                    let sizeLabel = '-';
                    if (itemsForArticle.length) {
                        itemsForArticle.forEach(it => {
                            const { qtyShipped, qtyPending } = getPaperBillDisplayQuantities(it, Number(it?.quantity || 0));
                            shippedQty += qtyShipped;
                            pendingQty += qtyPending;
                        });
                        sizeLabel = formatSizeAggregate(itemsForArticle);
                    } else {
                        let totalQty = Number(summaryMap[name] || 0) || 0;
                        if (!totalQty) {
                            for (const k of Object.keys(summaryMap)) {
                                if (normalizeItemKey(k) === nameNorm) {
                                    totalQty = Number(summaryMap[k] || 0) || 0;
                                    break;
                                }
                            }
                        }
                        const isDraft = String(inv.status || '').toLowerCase() === 'draft';
                        if (isDraft) {
                            pendingQty = totalQty;
                            shippedQty = 0;
                        } else {
                            shippedQty = totalQty;
                            pendingQty = 0;
                        }
                    }
                    articleShippedTotals[name] += shippedQty;
                    articlePendingTotals[name] += pendingQty;
                    return [shippedQty, pendingQty, sizeLabel];
                });

                rows.push([
                    invLabel,
                    String(inv.student_name || '-'),
                    getInvoiceStudentStandardLabel(inv),
                    getInvoiceSaleDateLabel(inv),
                    getInvoiceUserLabel(inv),
                    ...articleValues,
                    Number(amount.toFixed(2)),
                    String(inv.status || 'Draft'),
                    'Online',
                    String(inv.utr_no || '-'),
                ]);
            });

            rows.push([]);
            const totalsRow = ['TOTAL', '', '', '', ''];
            articleColumns.forEach(name => {
                totalsRow.push(Number((articleShippedTotals[name] || 0).toFixed(2)));
                totalsRow.push(Number((articlePendingTotals[name] || 0).toFixed(2)));
                totalsRow.push('');
            });
            totalsRow.push(Number(grandTotal.toFixed(2)), '', '', '');
            rows.push(totalsRow);

            const sheet = XLSX.utils.aoa_to_sheet(rows);
            sheet['!merges'] = sheet['!merges'] || [];
            for (let c = 0; c < 5; c++) {
                sheet['!merges'].push({ s: { r: 0, c }, e: { r: 1, c } });
            }
            let startCol2 = 5;
            articleColumns.forEach(() => {
                sheet['!merges'].push({ s: { r: 0, c: startCol2 }, e: { r: 0, c: startCol2 + 2 } });
                startCol2 += 3;
            });
            for (let c = startCol2; c < startCol2 + 4; c++) {
                sheet['!merges'].push({ s: { r: 0, c }, e: { r: 1, c } });
            }
            const headerRange2 = XLSX.utils.decode_range(sheet['!ref']);
            for (let r = 0; r <= 1; r++) {
                for (let c = headerRange2.s.c; c <= headerRange2.e.c; c++) {
                    const cellRef = XLSX.utils.encode_cell({ r, c });
                    sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
                    const alignment = { horizontal: 'center', vertical: 'center' };
                    const border = { top: { style: 'thin', color: { rgb: 'FF000000' } }, bottom: { style: 'thin', color: { rgb: 'FF000000' } }, left: { style: 'thin', color: { rgb: 'FF000000' } }, right: { style: 'thin', color: { rgb: 'FF000000' } } };
                    if (r === 0) {
                        sheet[cellRef].s = {
                            alignment,
                            font: { bold: true, color: { rgb: 'FFFFFFFF' } },
                            fill: { patternType: 'solid', fgColor: { rgb: 'FF1F4E79' } },
                            border,
                        };
                    } else {
                        sheet[cellRef].s = {
                            alignment,
                            font: { bold: true, color: { rgb: 'FF000000' } },
                            fill: { patternType: 'solid', fgColor: { rgb: 'FFB7DDE8' } },
                            border,
                        };
                    }
                }
            }
            // Style data rows and highlight pending items
            const borderThin = {
                top: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                bottom: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                left: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
                right: { style: 'thin', color: { rgb: 'FFE0E0E0' } }
            };

            for (let r = 2; r < rows.length; r++) {
                const rowData = rows[r];
                if (!rowData || !rowData[0] || rowData[0] === 'TOTAL' || rowData[0] === '') {
                    if (rowData && rowData[0] === 'TOTAL') {
                        for (let c = 0; c <= headerRange2.e.c; c++) {
                            const cellRef = XLSX.utils.encode_cell({ r, c });
                            sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
                            sheet[cellRef].s = {
                                font: { bold: true, name: 'Calibri', size: 11 },
                                alignment: { horizontal: c === 0 ? 'center' : (c === headerRange2.e.c || c === headerRange2.e.c - 1 || c === headerRange2.e.c - 2 ? 'right' : 'center') },
                                border: {
                                    top: { style: 'thin', color: { rgb: 'FF000000' } },
                                    bottom: { style: 'double', color: { rgb: 'FF000000' } }
                                }
                            };
                        }
                    }
                    continue;
                }

                const inv = onlineInvoices[r - 2];
                if (!inv) continue;

                const invoiceId = String(inv?.id || '').trim();
                const detailedItems = invoiceDetailsById.get(invoiceId) || [];
                const isInvDraft = String(inv.status || '').toLowerCase() === 'draft';
                const hasPendingItems = detailedItems.some(item => {
                    const raw = item?.is_pending;
                    const inferredPending = raw === true || raw === 1 || String(raw) === '1' || String(raw).toLowerCase() === 'true';
                    const explicitPending = Number(item?.quantity_pending || 0) > 0;
                    return inferredPending || explicitPending;
                });
                const isAnyPending = isInvDraft || hasPendingItems;

                for (let c = 0; c <= headerRange2.e.c; c++) {
                    const cellRef = XLSX.utils.encode_cell({ r, c });
                    sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };

                    let cellAlignment = { horizontal: 'center', vertical: 'center' };
                    if (c === 1 || c === 4) {
                        cellAlignment = { horizontal: 'left', vertical: 'center' };
                    } else if (c === headerRange2.e.c || c === headerRange2.e.c - 1 || c === headerRange2.e.c - 2) {
                        cellAlignment = { horizontal: 'right', vertical: 'center' };
                    }

                    if (c >= 5 && c < headerRange2.e.c - 4) {
                        const colOffset = (c - 5) % 3;
                        if (colOffset === 0 || colOffset === 1) {
                            cellAlignment = { horizontal: 'right', vertical: 'center' };
                        } else {
                            cellAlignment = { horizontal: 'center', vertical: 'center' };
                        }
                    }

                    let cellStyle = {
                        alignment: cellAlignment,
                        border: borderThin,
                        font: { name: 'Calibri', size: 11, color: { rgb: 'FF333333' } }
                    };

                    if (isAnyPending) {
                        let bgColor = 'FFFFF9E6'; 

                        if (c >= 5 && c < headerRange2.e.c - 4) {
                            const colIdx = Math.floor((c - 5) / 3);
                            const articleName = articleColumns[colIdx];
                            const articleNorm = normalizeItemKey(articleName);
                            
                            const itemsForArticle = detailedItems.filter(it => {
                                const nmRaw = String(it?.item_name || it?.dress || '').trim();
                                const nm = normalizeItemKey(nmRaw);
                                return nm === articleNorm;
                            });
                            const isThisArticlePending = itemsForArticle.some(it => {
                                const { qtyPending } = getPaperBillDisplayQuantities(it, Number(it?.quantity || 0));
                                return qtyPending > 0;
                            });

                            if (isThisArticlePending) {
                                bgColor = 'FFFFE599'; 
                            }
                        }

                        cellStyle.fill = { patternType: 'solid', fgColor: { rgb: bgColor } };
                        cellStyle.font.color = { rgb: 'FF7F6000' };
                        cellStyle.font.bold = true;
                    }

                    sheet[cellRef].s = cellStyle;
                }
            }

            sheet['!cols'] = Array(headerRange2.e.c - headerRange2.s.c + 1).fill({ wch: 14 });

            XLSX.utils.book_append_sheet(book, sheet, 'Draft Online Sales');
            sheetsAdded++;
        }

        if (sheetsAdded === 0) {
            showToast('No draft invoices to export.', 'error');
            console.error('exportDraftSaleXls: No sheets added');
            return;
        }

        console.log('exportDraftSaleXls: Calling XLSX.writeFile with', sheetsAdded, 'sheet(s)');
        XLSX.writeFile(book, fileName, { bookType: 'xlsx', cellStyles: true });

        console.log('exportDraftSaleXls: XLSX.writeFile completed successfully');
        showToast(`Drafts exported successfully in one file with ${sheetsAdded} sheet${sheetsAdded > 1 ? 's' : ''}.`);

    } catch (err) {
        console.error('exportDraftSaleXls: Error in export process', err);
        showToast('Export error: ' + (err?.message || 'Unknown error'), 'error');
    }
}


async function exportArticleSalesByStandardXls() {
    if (typeof XLSX === 'undefined') {
        showToast('XLS export library not loaded.', 'error');
        return;
    }

    if (!state.activeSchool?.id) {
        showToast('Select a school first.', 'error');
        return;
    }

    try {
        // Fetch all invoices from the API
        const invoicesResponse = await fetch(`${API_BASE}/invoices/school/${encodeURIComponent(state.activeSchool.id)}`);
        const invoicesPayload = await invoicesResponse.json();
        const allInvoices = Array.isArray(invoicesPayload?.data) ? invoicesPayload.data : [];

        // Filter to paid invoices only
        const paidInvoices = allInvoices.filter(inv => 
            String(inv?.status || '').trim().toLowerCase() === 'paid'
        );

        if (!paidInvoices.length) {
            showToast('No paid invoices found to export.', 'error');
            return;
        }

        // Collect all invoice IDs and fetch item details
        const invoiceIds = paidInvoices.map(inv => inv.id);
        const articleData = {}; // { article: { std: quantity, ... }, ... }
        const allStandards = new Set();

        // Fetch details for each invoice to get items and student standard
        const resolvedItemsList = await resolveInvoiceItemsBatch(paidInvoices);
        const itemResults = paidInvoices.map((inv, idx) => {
            const studentStd = String(inv?.student_std || inv?.std || '').trim();
            if (studentStd) allStandards.add(studentStd);
            return { items: Array.isArray(resolvedItemsList[idx]) ? resolvedItemsList[idx] : [], studentStd };
        });

        // Build the pivot table data
        itemResults.forEach(result => {
            const { items, studentStd } = result;
            items.forEach(item => {
                const itemName = String(item?.item_name || item?.dress || '').trim().toLowerCase();
                const quantity = Number(item?.quantity || 0);

                if (!itemName || quantity <= 0) return;

                if (!articleData[itemName]) {
                    articleData[itemName] = {};
                }
                articleData[itemName][studentStd] = (articleData[itemName][studentStd] || 0) + quantity;
            });
        });

        if (!Object.keys(articleData).length) {
            showToast('No article sales found in paid invoices.', 'error');
            return;
        }

        // Sort standards numerically if they are numbers
        const sortedStandards = Array.from(allStandards).sort((a, b) => {
            const aNum = parseInt(a);
            const bNum = parseInt(b);
            if (!isNaN(aNum) && !isNaN(bNum)) return aNum - bNum;
            return String(a).localeCompare(String(b));
        });

        // Build the Excel sheet
        const rows = [['Article', ...sortedStandards, 'Total']];
        let grandTotal = 0;

        Object.keys(articleData)
            .sort()
            .forEach(articleName => {
                const displayName = formatProductColumnLabel(articleName);
                const stdQuantities = [];
                let articleTotal = 0;

                sortedStandards.forEach(std => {
                    const qty = articleData[articleName][std] || 0;
                    stdQuantities.push(Number(qty));
                    articleTotal += qty;
                });

                grandTotal += articleTotal;
                rows.push([displayName, ...stdQuantities, Number(articleTotal)]);
            });

        // Add totals row
        rows.push(['TOTAL', ...sortedStandards.map(std => {
            let stdTotal = 0;
            Object.values(articleData).forEach(articlesStdMap => {
                stdTotal += articlesStdMap[std] || 0;
            });
            return Number(stdTotal);
        }), Number(grandTotal)]);

        const sheet = XLSX.utils.aoa_to_sheet(rows);
        
        // Format header row (bold-like styling with background)
        const headerRange = XLSX.utils.decode_range(sheet['!ref']);
        for (let col = headerRange.s.c; col <= headerRange.e.c; col++) {
            const cellRef = XLSX.utils.encode_cell({ r: 0, c: col });
            if (sheet[cellRef]) {
                sheet[cellRef].s = { alignment: { horizontal: 'center' }, font: { bold: true }, fill: { fgColor: { rgb: 'FFD3D3D3' } } };
            }
        }

        const book = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(book, sheet, 'Article Sales by Standard');

        const schoolName = String(state.activeSchool?.name || 'School').replace(/[^a-z0-9]+/gi, '_');
        const dateText = new Date().toISOString().slice(0, 10);
        const fileName = `${schoolName}_article_sales_by_standard_${dateText}.xlsx`;

        XLSX.writeFile(book, fileName, { bookType: 'xlsx', cellStyles: true });
        showToast('Article sales by standard XLS exported successfully.');
    } catch (err) {
        console.error('exportArticleSalesByStandardXls error', err);
        showToast('Error exporting article sales report', 'error');
    }
}

async function exportArticleSalesBySize() {
    if (typeof XLSX === 'undefined') {
        showToast('XLS export library not loaded.', 'error');
        return;
    }

    if (!state.activeSchool?.id) {
        showToast('Select a school first.', 'error');
        return;
    }

    try {
        showToast('Preparing export...', 'info');

        // Fetch all invoices from the API
        const invoicesResponse = await fetch(`${API_BASE}/invoices/school/${encodeURIComponent(state.activeSchool.id)}`);
        const invoicesPayload = await invoicesResponse.json();
        const allInvoices = Array.isArray(invoicesPayload?.data) ? invoicesPayload.data : [];

        // Filter to paid invoices only
        const paidInvoices = allInvoices.filter(inv => 
            String(inv?.status || '').trim().toLowerCase() === 'paid'
        );

        if (!paidInvoices.length) {
            showToast('No paid invoices found to export.', 'error');
            return;
        }

        // Resolve item details (reuses inv.items, bounded concurrency fallback)
        const itemResults = await resolveInvoiceItemsBatch(paidInvoices);

        // Group and aggregate sold quantities by (Item Name, Size)
        const salesGroup = {}; // { "pant||26": { itemName: "Pant", size: "26", totalQty: 3 }, ... }

        itemResults.forEach(items => {
            items.forEach(item => {
                const rawName = String(item?.item_name || item?.dress || '').trim();
                if (!rawName) return;
                const displayName = formatProductColumnLabel(rawName);
                const size = String(item?.size || '-').trim() || '-';
                const qty = Number(item?.quantity || 0) || 0;

                if (qty <= 0) return;

                const groupKey = `${displayName.toLowerCase()}||${size.toLowerCase()}`;
                if (!salesGroup[groupKey]) {
                    salesGroup[groupKey] = {
                        itemName: displayName,
                        size: size,
                        totalQty: 0
                    };
                }
                salesGroup[groupKey].totalQty += qty;
            });
        });

        if (!Object.keys(salesGroup).length) {
            showToast('No article sales found in paid invoices.', 'error');
            return;
        }

        // Sort by Item Name alphabetically, then by Size numerically/alphabetically
        const sortedSales = Object.values(salesGroup).sort((a, b) => {
            const cmp = a.itemName.localeCompare(b.itemName);
            if (cmp !== 0) return cmp;

            const aNum = Number(a.size);
            const bNum = Number(b.size);
            if (Number.isFinite(aNum) && Number.isFinite(bNum)) {
                return aNum - bNum;
            }
            return a.size.localeCompare(b.size);
        });

        // Build sheet rows
        const rows = [['Item Name', 'Item Size', 'Total number of Sold Items']];
        sortedSales.forEach(sale => {
            rows.push([
                sale.itemName,
                sale.size,
                Number(sale.totalQty)
            ]);
        });

        const sheet = XLSX.utils.aoa_to_sheet(rows);

        // Format header row with dark blue background and white bold text
        const headerRange = XLSX.utils.decode_range(sheet['!ref']);
        for (let col = headerRange.s.c; col <= headerRange.e.c; col++) {
            const cellRef = XLSX.utils.encode_cell({ r: 0, c: col });
            if (sheet[cellRef]) {
                sheet[cellRef].s = { 
                    alignment: { horizontal: 'center', vertical: 'center' }, 
                    font: { bold: true, color: { rgb: 'FFFFFFFF' } }, 
                    fill: { fgColor: { rgb: '1F4E79' } }
                };
            }
        }

        // Set columns width
        sheet['!cols'] = [
            { wch: 25 }, // Item Name
            { wch: 15 }, // Item Size
            { wch: 25 }  // Total number of Sold Items
        ];

        const book = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(book, sheet, 'Articles Sold by Size');

        const schoolName = String(state.activeSchool?.name || 'School').replace(/[^a-z0-9]+/gi, '_');
        const dateText = new Date().toISOString().slice(0, 10);
        const fileName = `${schoolName}_articles_sold_by_size_${dateText}.xlsx`;

        XLSX.writeFile(book, fileName, { bookType: 'xlsx', cellStyles: true });
        showToast('Articles sold by size XLS exported successfully.');
    } catch (err) {
        console.error('exportArticleSalesBySize error', err);
        showToast('Error exporting article sales by size report', 'error');
    }
}

function exportShoeSalesXls() {
    if (typeof XLSX === 'undefined') {
        showToast('XLS export library not loaded.', 'error');
        return;
    }

    if (!state.activeSchool?.id) {
        showToast('Select a school first.', 'error');
        return;
    }

    if (!state.shoeInvoices || state.shoeInvoices.length === 0) {
        showToast('No shoe invoices found to export.', 'error');
        return;
    }

    try {
        showToast('Preparing shoe sales export...', 'info');

        const topHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User', 'Shoes', '', 'PT Shoes', '', 'Total Amount'];
        const subHeader = ['Invoice ID', 'Student Name', 'Student Standard', 'Sale Date', 'User', 'Shoes Qty', 'Shoes Size', 'PT Shoes Qty', 'PT Shoes Size', 'Total Amount'];
        const rows = [topHeader, subHeader];

        // Sort invoices by date ascending
        const sortedInvoices = [...state.shoeInvoices].sort((a, b) => new Date(a.created_at) - new Date(b.created_at));

        let totalRegularQty = 0;
        let totalPTQty = 0;
        let grandTotalAmount = 0;

        sortedInvoices.forEach(inv => {
            const invoiceId = inv.invoice_number || '-';
            const studentName = inv.student_name || '-';
            const studentStd = inv.std || '-';
            const saleDate = new Date(inv.created_at).toLocaleDateString('en-IN', {
                day: 'numeric',
                month: 'short',
                year: 'numeric'
            });
            const user = formatUserLabel(inv.created_by);

            const items = Array.isArray(inv.items) ? inv.items : [];
            let regularQty = 0;
            let regularSize = '-';
            let ptQty = 0;
            let ptSize = '-';

            items.forEach(it => {
                const itemName = String(it.item_name || '').trim();
                if (itemName === 'Shoes') {
                    regularQty = Number(it.quantity || 0);
                    regularSize = String(it.size || '-');
                } else if (itemName === 'PT Shoes') {
                    ptQty = Number(it.quantity || 0);
                    ptSize = String(it.size || '-');
                }
            });

            const amount = Number(inv.total || 0);
            rows.push([
                invoiceId,
                studentName,
                studentStd,
                saleDate,
                user,
                regularQty,
                regularSize,
                ptQty,
                ptSize,
                amount
            ]);

            totalRegularQty += regularQty;
            totalPTQty += ptQty;
            grandTotalAmount += amount;
        });

        // Add TOTAL row at the bottom
        rows.push([
            'TOTAL',
            '',
            '',
            '',
            '',
            totalRegularQty,
            '',
            totalPTQty,
            '',
            Number(grandTotalAmount.toFixed(2))
        ]);

        const book = XLSX.utils.book_new();
        const sheet = XLSX.utils.aoa_to_sheet(rows);

        // Define cell merges
        sheet['!merges'] = [
            { s: { r: 0, c: 0 }, e: { r: 1, c: 0 } }, // Invoice ID
            { s: { r: 0, c: 1 }, e: { r: 1, c: 1 } }, // Student Name
            { s: { r: 0, c: 2 }, e: { r: 1, c: 2 } }, // Student Standard
            { s: { r: 0, c: 3 }, e: { r: 1, c: 3 } }, // Sale Date
            { s: { r: 0, c: 4 }, e: { r: 1, c: 4 } }, // User
            { s: { r: 0, c: 5 }, e: { r: 0, c: 6 } }, // Shoes category header (span Qty & Size)
            { s: { r: 0, c: 7 }, e: { r: 0, c: 8 } }, // PT Shoes category header (span Qty & Size)
            { s: { r: 0, c: 9 }, e: { r: 1, c: 9 } }  // Total Amount
        ];

        // Apply premium styling matching other exports
        const alignment = { horizontal: 'center', vertical: 'center' };
        const border = {
            top: { style: 'thin', color: { rgb: 'FF000000' } },
            bottom: { style: 'thin', color: { rgb: 'FF000000' } },
            left: { style: 'thin', color: { rgb: 'FF000000' } },
            right: { style: 'thin', color: { rgb: 'FF000000' } }
        };

        for (let r = 0; r <= 1; r++) {
            for (let c = 0; c <= 9; c++) {
                const cellRef = XLSX.utils.encode_cell({ r, c });
                sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
                if (r === 0) {
                    sheet[cellRef].s = {
                        alignment,
                        font: { bold: true, color: { rgb: 'FFFFFFFF' } },
                        fill: { patternType: 'solid', fgColor: { rgb: 'FF1F4E79' } },
                        border,
                    };
                } else {
                    sheet[cellRef].s = {
                        alignment,
                        font: { bold: true, color: { rgb: 'FF000000' } },
                        fill: { patternType: 'solid', fgColor: { rgb: 'FFB7DDE8' } },
                        border,
                    };
                }
            }
        }

        // Style data rows and highlight pending items
        const borderThin = {
            top: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
            bottom: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
            left: { style: 'thin', color: { rgb: 'FFE0E0E0' } },
            right: { style: 'thin', color: { rgb: 'FFE0E0E0' } }
        };

        for (let r = 2; r < rows.length - 1; r++) {
            const rowData = rows[r];
            const isRegPending = String(rowData[6]).includes('Pending');
            const isPtPending = String(rowData[8]).includes('Pending');
            const isAnyPending = isRegPending || isPtPending;

            for (let c = 0; c <= 9; c++) {
                const cellRef = XLSX.utils.encode_cell({ r, c });
                sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };

                // Determine alignment based on column type
                let cellAlignment = { horizontal: 'left', vertical: 'center' };
                if (c === 0 || c === 2 || c === 3 || c === 6 || c === 8) {
                    cellAlignment = { horizontal: 'center', vertical: 'center' };
                } else if (c === 5 || c === 7 || c === 9) {
                    cellAlignment = { horizontal: 'right', vertical: 'center' };
                }

                // Default style for data rows
                let cellStyle = {
                    alignment: cellAlignment,
                    border: borderThin,
                    font: { name: 'Calibri', size: 11, color: { rgb: 'FF333333' } }
                };

                if (isAnyPending) {
                    // Soft pastel warn yellow background for the entire row
                    let bgColor = 'FFFFF9E6'; 

                    // Slightly stronger amber highlight for the specific pending cell
                    if (isRegPending && (c === 5 || c === 6)) {
                        bgColor = 'FFFFE599'; 
                    } else if (isPtPending && (c === 7 || c === 8)) {
                        bgColor = 'FFFFE599'; 
                    }

                    cellStyle.fill = { patternType: 'solid', fgColor: { rgb: bgColor } };
                    cellStyle.font.color = { rgb: 'FF7F6000' }; // Dark gold/amber text for contrast
                    cellStyle.font.bold = true;
                }

                sheet[cellRef].s = cellStyle;
            }
        }

        // Style the TOTAL row at the bottom
        const totalRowIdx = rows.length - 1;
        for (let c = 0; c <= 9; c++) {
            const cellRef = XLSX.utils.encode_cell({ r: totalRowIdx, c });
            sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
            sheet[cellRef].s = {
                font: { bold: true },
                alignment: { horizontal: (c === 0 || c === 6 || c === 8) ? 'center' : ((c === 5 || c === 7 || c === 9) ? 'right' : 'left') },
                border: {
                    top: { style: 'thin', color: { rgb: 'FF000000' } },
                    bottom: { style: 'double', color: { rgb: 'FF000000' } }
                }
            };
        }

        // Set custom column widths for readability
        sheet['!cols'] = [
            { wch: 18 }, // Invoice ID
            { wch: 28 }, // Student Name
            { wch: 16 }, // Student Standard
            { wch: 16 }, // Sale Date
            { wch: 15 }, // User
            { wch: 12 }, // Shoes Qty
            { wch: 12 }, // Shoes Size
            { wch: 12 }, // PT Shoes Qty
            { wch: 12 }, // PT Shoes Size
            { wch: 15 }  // Total Amount
        ];

        XLSX.utils.book_append_sheet(book, sheet, 'Shoes Sales');

        const schoolName = String(state.activeSchool?.name || 'School').replace(/[^a-z0-9]+/gi, '_');
        const dateText = new Date().toISOString().slice(0, 10);
        const fileName = `${schoolName}_shoes_sales_${dateText}.xlsx`;

        XLSX.writeFile(book, fileName, { bookType: 'xlsx', cellStyles: true });
        showToast('Shoe sales XLS exported successfully.');
    } catch (err) {
        console.error('exportShoeSalesXls error', err);
        showToast('Error exporting shoe sales report', 'error');
    }
}

function exportShoeSalesBySizeXls() {
    if (typeof XLSX === 'undefined') {
        showToast('XLS export library not loaded.', 'error');
        return;
    }

    if (!state.activeSchool?.id) {
        showToast('Select a school first.', 'error');
        return;
    }

    if (!state.shoeInvoices || state.shoeInvoices.length === 0) {
        showToast('No shoe invoices found to export.', 'error');
        return;
    }

    try {
        showToast('Preparing shoe sales by size export...', 'info');

        const salesMap = {};
        state.shoeInvoices.forEach(inv => {
            const items = Array.isArray(inv.items) ? inv.items : [];
            items.forEach(it => {
                const itemName = String(it.item_name || 'Shoes').trim();
                const size = String(it.size || '-').trim();
                const qty = Number(it.quantity || 0);
                const price = Number(it.unit_price || 0);

                const key = `${itemName}_${size}`;
                if (!salesMap[key]) {
                    salesMap[key] = {
                        itemName,
                        size,
                        price,
                        totalQty: 0
                    };
                }
                salesMap[key].totalQty += qty;
            });
        });

        const salesList = Object.values(salesMap);

        if (salesList.length === 0) {
            showToast('No shoe sales details found in invoices.', 'error');
            return;
        }

        // Custom size sorting helper
        const compareShoeSizes = (a, b) => {
            const lowerA = String(a).toLowerCase().trim();
            const lowerB = String(b).toLowerCase().trim();
            
            const hasCA = lowerA.endsWith('c');
            const hasCB = lowerB.endsWith('c');
            
            if (hasCA && !hasCB) return -1;
            if (!hasCA && hasCB) return 1;
            
            const numA = parseInt(lowerA, 10);
            const numB = parseInt(lowerB, 10);
            
            if (!isNaN(numA) && !isNaN(numB)) {
                return numA - numB;
            }
            
            return lowerA.localeCompare(lowerB);
        };

        // Sort alphabetically by Item Name, then by Size using custom logic
        salesList.sort((a, b) => {
            const nameComp = a.itemName.localeCompare(b.itemName);
            if (nameComp !== 0) return nameComp;
            return compareShoeSizes(a.size, b.size);
        });

        // Build sheet rows
        const rows = [['Item Name', 'Item Size', 'Price', 'Total number of Sold Items', 'Total Amount']];
        let totalSold = 0;
        let grandTotalAmount = 0;

        salesList.forEach(sale => {
            const itemTotal = Number(sale.totalQty) * Number(sale.price || 0);
            rows.push([
                sale.itemName,
                sale.size,
                Number(sale.price || 0),
                Number(sale.totalQty),
                itemTotal
            ]);
            totalSold += Number(sale.totalQty);
            grandTotalAmount += itemTotal;
        });

        // Add a bold TOTAL row at the bottom of the size ledger
        rows.push([
            'TOTAL',
            '',
            '',
            totalSold,
            Number(grandTotalAmount.toFixed(2))
        ]);

        const book = XLSX.utils.book_new();
        const sheet = XLSX.utils.aoa_to_sheet(rows);

        // Format header row with dark blue background and white bold text
        const headerRange = XLSX.utils.decode_range(sheet['!ref']);
        for (let col = headerRange.s.c; col <= headerRange.e.c; col++) {
            const cellRef = XLSX.utils.encode_cell({ r: 0, c: col });
            if (sheet[cellRef]) {
                sheet[cellRef].s = { 
                    alignment: { horizontal: 'center', vertical: 'center' }, 
                    font: { bold: true, color: { rgb: 'FFFFFFFF' } }, 
                    fill: { patternType: 'solid', fgColor: { rgb: 'FF1F4E79' } }
                };
            }
        }

        // Style the TOTAL row at the bottom
        const totalRowIdx = rows.length - 1;
        for (let c = 0; c <= 4; c++) {
            const cellRef = XLSX.utils.encode_cell({ r: totalRowIdx, c: c });
            sheet[cellRef] = sheet[cellRef] || { t: 's', v: '' };
            sheet[cellRef].s = {
                font: { bold: true },
                alignment: { horizontal: c === 0 || c === 1 ? 'center' : (c === 3 || c === 4 || c === 2 ? 'right' : 'left') },
                border: {
                    top: { style: 'thin', color: { rgb: 'FF000000' } },
                    bottom: { style: 'double', color: { rgb: 'FF000000' } }
                }
            };
        }

        // Set columns width
        sheet['!cols'] = [
            { wch: 25 }, // Item Name
            { wch: 15 }, // Item Size
            { wch: 12 }, // Price
            { wch: 25 }, // Total number of Sold Items
            { wch: 18 }  // Total Amount
        ];

        XLSX.utils.book_append_sheet(book, sheet, 'Shoe Stock Sold by Size');

        const schoolName = String(state.activeSchool?.name || 'School').replace(/[^a-z0-9]+/gi, '_');
        const dateText = new Date().toISOString().slice(0, 10);
        const fileName = `${schoolName}_shoes_sold_by_size_${dateText}.xlsx`;

        XLSX.writeFile(book, fileName, { bookType: 'xlsx', cellStyles: true });
        showToast('Shoe sales by size XLS exported successfully.');
    } catch (err) {
        console.error('exportShoeSalesBySizeXls error', err);
        showToast('Error exporting shoe sales by size report', 'error');
    }
}

async function exportCombinedStockAndSalesXls() {
    if (typeof XLSX === 'undefined') {
        showToast('XLS export library not loaded.', 'error');
        return;
    }

    if (!state.activeSchool?.id) {
        showToast('Select a school first.', 'error');
        return;
    }

    showToast('Preparing combined Stock & Sold Report...', 'info');

    try {
        // 1. Fetch Remaining Stocks from backend
        const stockResp = await fetch(`${API_BASE}/stocks/total-remaining-report?school_id=${encodeURIComponent(state.activeSchool.id)}`);
        const stockData = await stockResp.json().catch(() => ({}));
        const remainingRows = (stockResp.ok && stockData?.success && Array.isArray(stockData.rows)) ? stockData.rows : [];

        // 2. Fetch all Paid invoices for Articles Sold by Size
        const invResp = await fetch(`${API_BASE}/invoices/school/${encodeURIComponent(state.activeSchool.id)}?status=paid`);
        const invPayload = await invResp.json().catch(() => ({}));
        const paidInvoices = Array.isArray(invPayload?.data)
            ? invPayload.data.filter(inv => String(inv?.status || '').trim().toLowerCase() === 'paid')
            : [];
        const itemResults = await resolveInvoiceItemsBatch(paidInvoices);

        const salesGroup = {};
        itemResults.forEach(items => {
            (items || []).forEach(item => {
                const rawName = String(item?.item_name || item?.dress || '').trim();
                if (!rawName) return;
                const displayName = rawName.replace(/_/g, ' ').replace(/\s+/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
                const size = String(item?.size || '-').trim() || '-';
                const qty = Number(item?.quantity || 0) || 0;
                if (qty <= 0) return;

                const groupKey = `${displayName.toLowerCase()}||${size.toLowerCase()}`;
                if (!salesGroup[groupKey]) {
                    salesGroup[groupKey] = { itemName: displayName, size, totalQty: 0 };
                }
                salesGroup[groupKey].totalQty += qty;
            });
        });

        const sortedSales = Object.values(salesGroup).sort((a, b) => {
            const cmp = a.itemName.localeCompare(b.itemName);
            if (cmp !== 0) return cmp;
            const aNum = Number(a.size);
            const bNum = Number(b.size);
            if (Number.isFinite(aNum) && Number.isFinite(bNum)) return aNum - bNum;
            return a.size.localeCompare(b.size);
        });

        if (!remainingRows.length && !sortedSales.length) {
            showToast('No stock or sales records found to export.', 'warning');
            return;
        }

        // 3. Build single combined worksheet with full stock & sales summaries
        const itemTotals = {};
        remainingRows.forEach(r => {
            const name = String(r.item || '').trim() || '-';
            if (!itemTotals[name]) itemTotals[name] = { item: name, avail: 0, sold: 0 };
            itemTotals[name].avail += Number(r.stock || 0);
            itemTotals[name].sold += Number(r.sold_stock || 0);
        });

        const sheetRows = [];
        sheetRows.push(['SECTION 1: ITEM & SIZE STOCK SUMMARY']);
        sheetRows.push(['Item', 'Size', 'Available Stock', 'Sold Stock', 'Total Stock']);
        if (remainingRows.length) {
            remainingRows.forEach(r => {
                const avail = Number(r.stock || 0);
                const sold = Number(r.sold_stock || 0);
                sheetRows.push([String(r.item || ''), String(r.size || '-'), avail, sold, avail + sold]);
            });
        } else {
            sheetRows.push(['No remaining stock records', '-', 0, 0, 0]);
        }

        sheetRows.push([]);
        sheetRows.push(['SECTION 2: STOCK BY ITEM (TOTAL QUANTITY)']);
        sheetRows.push(['Item', 'Total Available Stock', 'Total Sold Stock', 'Total Stock']);
        const itemSummaryList = Object.values(itemTotals).sort((a, b) => a.item.localeCompare(b.item));
        if (itemSummaryList.length) {
            itemSummaryList.forEach(t => {
                sheetRows.push([t.item, t.avail, t.sold, t.avail + t.sold]);
            });
        } else {
            sheetRows.push(['No stock items', 0, 0, 0]);
        }

        sheetRows.push([]);
        sheetRows.push(['SECTION 3: ARTICLES SOLD BY SIZE (PAID BILLS)']);
        sheetRows.push(['Item Name', 'Item Size', 'Total Sold Quantity']);
        if (sortedSales.length) {
            sortedSales.forEach(s => {
                sheetRows.push([s.itemName, s.size, Number(s.totalQty)]);
            });
        } else {
            sheetRows.push(['No paid sales recorded yet', '-', 0]);
        }

        const sheet = XLSX.utils.aoa_to_sheet(sheetRows);
        sheet['!cols'] = [{ wch: 28 }, { wch: 16 }, { wch: 20 }, { wch: 16 }, { wch: 16 }];

        const book = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(book, sheet, 'Stock & Sales Report');

        const schoolName = String(state.activeSchool?.name || 'School').replace(/[^a-z0-9]+/gi, '_');
        const dateText = new Date().toISOString().slice(0, 10);
        const fileName = `${schoolName}_stock_and_sold_report_${dateText}.xlsx`;

        XLSX.writeFile(book, fileName, { bookType: 'xlsx', cellStyles: true });
        showToast('Combined Stock & Sold Report exported successfully.');
    } catch (err) {
        console.error('exportCombinedStockAndSalesXls error', err);
        showToast(`Export error: ${err?.message || 'Unable to export combined stock report'}`, 'error');
    }
}

function exportTotalRemainingStocksXls() {
    if (typeof XLSX === 'undefined') {
        showToast('XLS export library not loaded.', 'error');
        return;
    }

    if (!state.activeSchool?.id) {
        showToast('Select a school first.', 'error');
        return;
    }

    const url = `${API_BASE}/stocks/total-remaining-report?school_id=${encodeURIComponent(state.activeSchool.id)}`;
    fetch(url)
        .then(async (res) => {
            let data = {};
            try {
                data = await res.json();
            } catch (e) {
                data = {};
            }
            return { status: res.status, data };
        })
        .then(({ status, data }) => {
            if (status < 200 || status >= 300 || !data?.success) {
                showToast(data?.message || 'Failed to export total remaining stocks', 'error');
                return;
            }

            const rowsData = Array.isArray(data.rows) ? data.rows : [];

            if (!rowsData.length) {
                showToast('No stock records found for this school.', 'error');
                return;
            }

            const rows = [
                ['Item', 'Size', 'Available Stock']
            ];

            rowsData.forEach((row) => {
                rows.push([
                    String(row.item || ''),
                    String(row.size || ''),
                    Number(row.stock || 0)
                ]);
            });

            const sheet = XLSX.utils.aoa_to_sheet(rows);
            const book = XLSX.utils.book_new();
            XLSX.utils.book_append_sheet(book, sheet, 'Total Remaining Stocks');

            const schoolName = String(state.activeSchool?.name || 'School').replace(/[^a-z0-9]+/gi, '_');
            const dateText = new Date().toISOString().slice(0, 10);
            const fileName = `${schoolName}_total_remaining_stocks_${dateText}.xlsx`;

            XLSX.writeFile(book, fileName, { bookType: 'xlsx', cellStyles: true });
            showToast('Total remaining stocks XLS exported successfully.');
        })
        .catch((err) => {
            console.error('exportTotalRemainingStocksXls error', err);
            showToast('Connection error while exporting total remaining stocks', 'error');
        });
}

function renderInvoicesTable() {
    const tbody = document.querySelector('#invoices-table tbody');
    if (!tbody) return;
    tbody.innerHTML = '';

    const filtered = state.invoices.filter(inv => {
        const status = String(inv?.status || '').trim().toLowerCase();
        return status === 'draft';
    });

    // Sort by created_at descending
    filtered.sort((a, b) => {
        const aTime = Date.parse(a.created_at || '') || 0;
        const bTime = Date.parse(b.created_at || '') || 0;
        return bTime - aTime;
    });

    const totalPages = Math.ceil(filtered.length / DRAFT_BILLS_PER_PAGE) || 1;
    if (state.draftBillsCurrentPage > totalPages) state.draftBillsCurrentPage = totalPages;
    if (state.draftBillsCurrentPage < 1) state.draftBillsCurrentPage = 1;

    const startIndex = (state.draftBillsCurrentPage - 1) * DRAFT_BILLS_PER_PAGE;
    const endIndex = Math.min(startIndex + DRAFT_BILLS_PER_PAGE, filtered.length);
    const paginated = filtered.slice(startIndex, endIndex);

    const paginationControls = document.getElementById('draft-invoices-pagination');
    const pageInfo = document.getElementById('draft-invoices-page-info');
    const btnPrev = document.getElementById('btn-prev-draft-invoice-page');
    const btnNext = document.getElementById('btn-next-draft-invoice-page');

    if (pageInfo) pageInfo.textContent = `Page ${state.draftBillsCurrentPage} of ${totalPages}`;
    if (btnPrev) btnPrev.disabled = state.draftBillsCurrentPage === 1;
    if (btnNext) btnNext.disabled = state.draftBillsCurrentPage === totalPages;
    if (paginationControls) {
        paginationControls.style.display = totalPages > 1 ? 'flex' : 'none';
    }

    paginated.forEach(inv => {
        const amount = Number(inv.total ?? inv.amount ?? 0);
        const status = inv.status || 'Pending';
        const paymentMode = (inv.payment_mode || 'cash').toUpperCase();
        const statusCls = status === 'Paid' ? 'badge-success' : (status === 'Draft' ? 'badge-outline' : 'badge-warning');
        let invoiceLabel = String(inv.invoice_number || '').trim();
        if (!invoiceLabel) {
            invoiceLabel = `INV-${String(inv.id || 'NA').split('-')[0].toUpperCase()}`;
        }

        const invDate = inv?.created_at ? new Date(inv.created_at) : null;
        const invDateText = invDate ? invDate.toLocaleDateString('en-IN') : '-';

        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td class="font-medium">#${invoiceLabel}</td>
            <td>${escapeHtml(inv.student_name || '-')}</td>
            <td>
                <div class="font-medium">${escapeHtml(inv.student_parent || '-')}</div>
                <div class="text-xs text-muted">${escapeHtml(inv.student_mobile || '')}</div>
            </td>
            <td><span class="badge badge-outline">${escapeHtml(inv.student_std || inv.std || '-')}</span></td>
            <td>${invDateText}</td>
            <td><span class="badge badge-secondary">${paymentMode}</span></td>
            <td class="font-bold text-primary">₹${amount.toFixed(2)}</td>
            <td>
                <span class="badge ${statusCls}">${status}</span>
                ${state.returnedInvoiceIds?.has(String(inv.id)) ? '<span class="badge badge-warning" style="margin-left:4px;">Returned</span>' : ''}
            </td>
            <td class="text-right">
                <button class="btn btn-outline btn-sm" onclick="viewInvoice(event, '${inv.id}')" title="View invoice">
                    <i class="ph ph-eye"></i> View
                </button>
                ${String(status).trim().toLowerCase() === 'draft' ? `
                <button class="btn btn-outline btn-sm" style="color:var(--success); border-color:var(--success);" onclick="markDraftInvoicePaid(event, '${inv.id}')" title="Mark this draft invoice as paid">
                    <i class="ph ph-check-circle"></i> Mark as Paid
                </button>` : ''}
                <button class="btn btn-outline btn-sm" style="color:var(--danger); border-color:var(--danger); margin-left:0.4rem;" onclick="deleteInvoice(event, '${inv.id}')" title="Delete this invoice and restore stock">
                    <i class="ph ph-trash"></i> Delete
                </button>
            </td>
        `;
        tbody.appendChild(tr);
    });

    if (!paginated.length) {
        const tr = document.createElement('tr');
        tr.innerHTML = `<td colspan="8" class="text-center text-muted">No invoices found.</td>`;
        tbody.appendChild(tr);
    }
}

function changeDraftInvoicesPage(delta) {
    state.draftBillsCurrentPage += delta;
    renderInvoicesTable();
}
window.changeDraftInvoicesPage = changeDraftInvoicesPage;

let confirmPaymentMode = 'cash';

window.setConfirmPaymentMode = function (mode) {
    const normalized = String(mode || '').toLowerCase();
    if (normalized !== 'cash' && normalized !== 'online') return;

    confirmPaymentMode = normalized;

    const buttons = document.querySelectorAll('#payment-confirm-modal .payment-mode-btn');
    buttons.forEach(btn => {
        if (btn.dataset.mode === normalized) btn.classList.add('active');
        else btn.classList.remove('active');
    });

    const utrContainer = document.getElementById('confirm-payment-utr-container');
    const utrInput = document.getElementById('confirm-payment-utr-input');
    if (utrContainer) {
        if (normalized === 'online') {
            utrContainer.style.display = 'block';
        } else {
            utrContainer.style.display = 'none';
            if (utrInput) utrInput.value = '';
        }
    }
};

window.submitDraftPayment = function () {
    const invoiceId = document.getElementById('confirm-payment-invoice-id').value;
    if (!invoiceId) return;

    const mode = confirmPaymentMode;
    const utr = document.getElementById('confirm-payment-utr-input')?.value?.trim() || '';

    if (mode === 'online' && !utr) {
        showToast('Please enter UTR number for online payment.', 'error');
        return;
    }

    closeModal('payment-confirm-modal');
    showLoadingOverlay();

    // First attempt atomic Paid transition (stock is validated & deducted on the server before status changes)
    fetch(`${API_BASE}/invoices/${invoiceId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            status: 'Paid',
            payment_mode: mode,
            utr_no: utr || null
        }),
    })
        .then(res => res.json().then(data => ({ status: res.status, data })))
        .then(({ status, data }) => {
            if (status >= 200 && status < 300) {
                // Now clear any pending flags on the newly Paid invoice
                return fetch(`${API_BASE}/invoices/${invoiceId}/details`)
                    .then(res => res.json())
                    .then(detData => {
                        const items = Array.isArray(detData?.items) ? detData.items : [];
                        const pendingItems = items.filter(item => item.is_pending === true);
                        const markReadyPromises = pendingItems.map(item =>
                            fetch(`${API_BASE}/invoices/${invoiceId}/mark-item-ready`, {
                                method: 'POST',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ item_name: item.item_name }),
                            })
                        );
                        return Promise.all(markReadyPromises);
                    })
                    .catch(err => console.warn('Could not clear pending items after marking paid:', err))
                    .finally(() => {
                        hideLoadingOverlay();
                        showToast('Invoice marked as paid successfully.');
                        fetchInvoices({ force: true }).finally(() => {
                            loadStocks();
                            switchNav('billing');
                            openGeneratedInvoice(String(invoiceId));
                        });
                    });
            }
            hideLoadingOverlay();
            showToast(data?.message || 'Failed to mark invoice as paid.', 'error', 7500);
        })
        .catch(err => {
            hideLoadingOverlay();
            console.error('markDraftInvoicePaid error', err);
            showToast('Connection error while marking invoice as paid.', 'error');
        });
};

window.markDraftInvoicePaid = function (event, invoiceId) {
    if (event) event.stopPropagation();
    if (!invoiceId) return;

    document.getElementById('confirm-payment-invoice-id').value = invoiceId;
    setConfirmPaymentMode('cash');
    openModal('payment-confirm-modal');
};

window.markInvoiceItemReady = function (invoiceId, itemName) {
    if (!invoiceId || !itemName) return;
    
    fetch(`${API_BASE}/invoices/${invoiceId}/mark-item-ready`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ item_name: itemName }),
    })
        .then(res => res.json().then(data => ({ status: res.status, data })))
        .then(({ status, data }) => {
            if (status >= 200 && status < 300) {
                showToast(`${itemName} marked as ready!`);
                fetchInvoices({ force: true });
                return;
            }
            showToast(data?.message || 'Failed to mark item as ready.', 'error');
        })
        .catch(err => {
            console.error('markInvoiceItemReady error', err);
            showToast('Connection error while marking item as ready.', 'error');
        });
};

function findAvailableStockForDraftItem(itemName, size, std) {
    const stocks = Array.isArray(state.stocks) ? state.stocks : [];
    const normItem = normalizeItemKey(itemName);
    const normSize = String(size || '').trim().toLowerCase();
    const cleanSize = normSize === '-' ? '' : normSize;
    const normStd = String(std || '').trim().toLowerCase();

    let bestMatch = null;
    let bestScore = -1;
    stocks.forEach(s => {
        const sItem = normalizeItemKey(s?.item || '');
        const sSize = String(s?.size || '').trim().toLowerCase();
        if (sItem !== normItem || sSize !== cleanSize) return;
        const sStd = String(s?.standard || '').trim().toLowerCase();
        let score = 10;
        if (normStd && sStd === normStd) score += 20;
        if (score > bestScore) {
            bestScore = score;
            bestMatch = s;
        }
    });
    return bestMatch ? (Number(bestMatch.stock) || 0) : 0;
}

function openDraftBillInBillingPOS(invoiceId) {
    const inv = (state.invoices || []).find(i => String(i.id) === String(invoiceId));
    if (!inv) {
        showToast('Draft invoice not found.', 'error');
        return;
    }
    const student = (state.students || []).find(s => String(s.id) === String(inv.student_id));
    if (!student) {
        showToast('Student record not found for this draft.', 'error');
        return;
    }

    state.activeBillingStudent = student;
    state.editingDraftInvoiceId = String(inv.id);
    state.cart = {};
    state.billingSizeByItemId = {};
    state.billingPriceByItemId = {};
    state.pendingItems.clear();

    const prefillItems = (items) => {
        (items || []).forEach(line => {
            const lineKey = normalizeItemKey(line.item_name || line.dress || '');
            const posItem = (state.posItems || []).find(p => normalizeItemKey(p.name) === lineKey);
            if (!posItem) return;
            const qty = Number(line.quantity || 0) || 0;
            if (qty <= 0) return;
            state.cart[posItem.id] = qty;
            if (line.size && line.size !== '-') state.billingSizeByItemId[posItem.id] = String(line.size);
            if (Number(line.unit_price) > 0) state.billingPriceByItemId[posItem.id] = Number(line.unit_price);
        });
        switchNav('billing-pos');
        const fullSetCb = document.getElementById('full-uniform-set-checkbox');
        if (fullSetCb) fullSetCb.checked = false;
        renderPOSItems('');
        updateCartUI();
        showToast(`Loaded Draft #${inv.invoice_number || ''} into Billing POS. Edit items/sizes or confirm payment.`, 'info');
    };

    if (Array.isArray(inv.items) && inv.items.length) {
        prefillItems(inv.items);
    } else {
        fetch(`${API_BASE}/invoices/${encodeURIComponent(inv.id)}/details`)
            .then(r => r.json())
            .then(d => prefillItems(Array.isArray(d?.items) ? d.items : []))
            .catch(() => prefillItems([]));
    }
}

function renderDraftBillsWithPendingItems() {
    const container = document.getElementById('draft-bills-container');
    if (!container) return;
    
    container.innerHTML = '';

    const invoices = Array.isArray(state.invoices) ? state.invoices : [];
    if (!invoices.length) {
        container.innerHTML = '<div class="empty-state"><i class="ph ph-inbox"></i><p>No draft bills found.</p></div>';
        return;
    }

    const draftInvoices = invoices.filter(inv => String(inv?.status || '').trim().toLowerCase() === 'draft');
    if (!draftInvoices.length) {
        container.innerHTML = '<div class="empty-state"><i class="ph ph-inbox"></i><p>No draft bills found.</p></div>';
        return;
    }

    const renderResolvedDrafts = (itemsList) => {
        const results = draftInvoices.map((inv, idx) => ({
            invoice: inv,
            items: Array.isArray(itemsList[idx]) ? itemsList[idx] : [],
        }));
        const draftBillsWithPending = results.filter(({ invoice }) => {
            return String(invoice?.status || '').trim().toLowerCase() === 'draft';
        });

        container.innerHTML = '';

        if (!draftBillsWithPending.length) {
            container.innerHTML = '<div class="empty-state"><i class="ph ph-inbox"></i><p>No draft bills found.</p></div>';
            return;
        }

        draftBillsWithPending.forEach(({ invoice: inv, items: resolvedItems }) => {
        const allItemsReady = resolvedItems.length > 0 && resolvedItems.every(it => {
            const avail = findAvailableStockForDraftItem(it.item_name || it.dress, it.size, inv.student_std);
            return avail >= (Number(it.quantity) || 1);
        });
        const invoiceCard = document.createElement('div');
        invoiceCard.className = 'card mb-3';
        invoiceCard.style.borderLeft = allItemsReady ? '4px solid #10B981' : '4px solid #ff9800';
        
        let invoiceLabel = String(inv.invoice_number || '').trim();
        if (!invoiceLabel) {
            invoiceLabel = `INV-${String(inv.id || 'NA').split('-')[0].toUpperCase()}`;
        }

        const amount = Number(inv.total ?? inv.amount ?? 0);
        
        invoiceCard.innerHTML = `
            <div class="card-header" style="background: ${allItemsReady ? '#ECFDF5' : '#fff3cd'}; border-bottom: 1px solid ${allItemsReady ? '#A7F3D0' : '#ffe082'};">
                <div class="flex-between">
                    <div>
                        <h4 style="margin: 0; color: ${allItemsReady ? '#047857' : '#ff6f00'};">#${invoiceLabel}</h4>
                        <p style="margin: 4px 0 0 0; font-size: 0.9em; color: #666;">Student: <strong>${escapeHtml(inv.student_name || '-')}</strong> (Std: ${escapeHtml(inv.student_std || '-')})</p>
                    </div>
                    <div style="text-align: right;">
                        <p style="margin: 0; font-size: 1.1em; color: ${allItemsReady ? '#047857' : '#ff6f00'}; font-weight: bold;">₹${amount.toFixed(2)}</p>
                        <p style="margin: 4px 0 0 0; font-size: 0.85em;">
                            <span class="badge ${allItemsReady ? 'badge-success' : 'badge-warning'}">
                                ${allItemsReady ? 'ALL STOCK AVAILABLE — READY' : 'WAITING FOR STOCK'}
                            </span>
                        </p>
                    </div>
                </div>
            </div>
            <div class="card-body" id="draft-bill-items-${inv.id}">
                <p class="text-muted">Loading items...</p>
            </div>
            <div class="card-footer">
                <button class="btn btn-outline btn-sm" onclick="openGeneratedInvoice('${inv.id}')" title="View invoice">
                    <i class="ph ph-eye"></i> View Invoice
                </button>
                <button class="btn btn-primary btn-sm" onclick="openDraftBillInBillingPOS('${inv.id}')" style="margin-left: 0.5rem;">
                    <i class="ph ph-pencil-simple"></i> Edit / Pay in Billing POS
                </button>
                <button class="btn btn-outline btn-sm" onclick="deleteInvoice(null, '${inv.id}')" style="margin-left: 0.5rem;">
                    <i class="ph ph-trash"></i> Delete
                </button>
            </div>
        `;

        container.appendChild(invoiceCard);

        const cachedItems = Array.isArray(resolvedItems) && resolvedItems.length ? resolvedItems : [];
        const renderInvoiceItems = (items) => {
            const itemsContainer = document.getElementById(`draft-bill-items-${inv.id}`);
            if (!itemsContainer) return;

            if (!items.length) {
                itemsContainer.innerHTML = '<p class="text-muted">No items in this bill.</p>';
                return;
            }

            const itemsHtml = items.map(item => {
                const qty = Number(item?.quantity || 0) || 1;
                const availStock = findAvailableStockForDraftItem(item.item_name || item.dress, item.size, inv.student_std);
                const isAvailableNow = availStock >= qty;

                return `
                    <div style="display: flex; justify-content: space-between; align-items: center; padding: 8px 0; border-bottom: 1px solid #eee;">
                        <div>
                            <strong>${getDisplayItemName(item.item_name || item.dress || 'Item', inv.student_std)}</strong>
                            <p style="margin: 4px 0 0 0; font-size: 0.9em; color: #666;">
                                Qty: ${qty}${item.size ? ` | Size: ${escapeHtml(item.size)}` : ''} | ₹${Number(item.unit_price || 0).toFixed(2)}
                            </p>
                        </div>
                        <div>
                            ${isAvailableNow
                                ? `<span class="badge badge-success">✓ IN STOCK (${availStock} avail)</span>`
                                : `<span class="badge badge-warning">⏳ OUT OF STOCK (${availStock} avail / need ${qty})</span>`
                            }
                        </div>
                    </div>
                `;
            }).join('');

            itemsContainer.innerHTML = itemsHtml;
        };

        if (cachedItems.length) {
            renderInvoiceItems(cachedItems);
        } else {
            fetch(`${API_BASE}/invoices/${inv.id}/details`)
                .then(res => res.json())
                .then(data => {
                    const fetchedItems = Array.isArray(data?.items) ? data.items : [];
                    if (fetchedItems.length) cacheInvoiceItems(inv.id, fetchedItems);
                    renderInvoiceItems(fetchedItems);
                })
                .catch(err => {
                    console.error('Failed to load invoice items:', err);
                    const itemsContainer = document.getElementById(`draft-bill-items-${inv.id}`);
                    if (itemsContainer) itemsContainer.innerHTML = '<p class="text-danger">Failed to load items.</p>';
                });
        }
        });
    };

    if (draftInvoices.every(inv => Array.isArray(inv?.items))) {
        renderResolvedDrafts(draftInvoices.map(inv => inv.items));
    } else {
        container.innerHTML = '<div class="text-muted p-3">Loading pending bills...</div>';
        resolveInvoiceItemsBatch(draftInvoices)
            .then(renderResolvedDrafts)
            .catch(err => {
                console.error('renderDraftBillsWithPendingItems error:', err);
                container.innerHTML = '<div class="empty-state"><i class="ph ph-warning-circle"></i><p>Failed to load pending bills.</p></div>';
            });
    }
}


// Draft bills UI and item-ready helpers restored.


let studentCart = {};
let addStudentPaymentMode = 'cash';

function setAddStudentPaymentMode(mode) {
    const normalized = String(mode || '').toLowerCase();
    if (normalized !== 'cash' && normalized !== 'online') return;

    addStudentPaymentMode = normalized;

    const buttons = document.querySelectorAll('.add-student-payment-btn');
    buttons.forEach(btn => {
        if (btn.dataset.mode === normalized) btn.classList.add('active');
        else btn.classList.remove('active');
    });

    const utrContainer = document.getElementById('add-student-utr-container');
    const utrInput = document.getElementById('add-student-utr');
    if (utrContainer) {
        if (normalized === 'online') {
            utrContainer.classList.remove('hidden');
        } else {
            utrContainer.classList.add('hidden');
            if (utrInput) utrInput.value = '';
        }
    }
}

function renderStudentPOSItems(filterText = '') {
    const grid = document.getElementById('modal-pos-items-grid');
    if (!grid) return;
    grid.innerHTML = '';

    if (!state.posItems.length) {
        grid.innerHTML = '<div class="empty-cart text-center text-muted p-4"><p>No products configured in uniform_prices.</p></div>';
        return;
    }

    const lower = String(filterText || '').toLowerCase();
    const genderToken = getStudentGenderToken();
    const filtered = state.posItems
        .filter(item => item.name.toLowerCase().includes(lower))
        .filter(item => shouldShowItemForGender(item, genderToken));

    sortPosItems(filtered, genderToken).forEach(item => {
        const entry = studentCart[item.id] || { qty: 0, size: '' };
        const sizes = item.sizes?.length ? item.sizes : ['XS', 'S', 'M', 'L', 'XL'];
        const options = sizes.map(s => `<option value="${s}">${s}</option>`).join('');

        const card = document.createElement('div');
        card.className = 'product-card';
        card.innerHTML = `
            <div class="product-image">${renderProductIconMarkup(item)}</div>
            <div class="product-info">
                <div class="product-title">${getDisplayItemName(item)}</div>
                <div class="size-select-container mt-2">
                    <select class="size-select" onchange="updateStudentItemSize(${item.id}, this.value)">
                        <option value="">Size</option>
                        ${options}
                    </select>
                </div>
                <div class="qty-controls mt-2">
                    <button class="qty-btn" onclick="updateStudentItemQty(${item.id}, -1)"><i class="ph ph-minus"></i></button>
                    <span class="qty-display">${entry.qty || 0}</span>
                    <button class="qty-btn" onclick="updateStudentItemQty(${item.id}, 1)"><i class="ph ph-plus"></i></button>
                </div>
            </div>
        `;

        grid.appendChild(card);
        const select = card.querySelector('.size-select');
        if (select && entry.size) select.value = entry.size;
    });
}

function updateStudentItemQty(itemId, change) {
    const current = studentCart[itemId] || { qty: 0, size: '' };
    const nextQty = current.qty + change;
    if (nextQty <= 0) delete studentCart[itemId];
    else studentCart[itemId] = { qty: nextQty, size: current.size };

    renderStudentPOSItems(document.getElementById('search-items-student')?.value || '');
    updateStudentCartUI();
}

function updateStudentItemSize(itemId, size) {
    const current = studentCart[itemId] || { qty: 0, size: '' };
    studentCart[itemId] = { qty: current.qty, size };
    updateStudentCartUI();
}

function getStudentGenderToken() {
    return getGenderToken(document.getElementById('add-student-gender')?.value || '');
}

function getSelectedStudentStandard() {
    const raw = String(document.getElementById('add-student-class')?.value || '').trim();
    if (!raw) return '';
    const parsed = Number(raw);
    if (Number.isNaN(parsed)) {
        return raw;
    }
    if (!Number.isFinite(parsed) || parsed <= 0) return '';
    return String(Math.trunc(parsed));
}

function getStudentItemUnitPrice(item, size) {
    if (!item) return 0;

    const genderToken = getStudentGenderToken();
    const standardToken = getSelectedStudentStandard();

    return resolveCatalogUnitPrice(item, standardToken, genderToken);
}

function updateStudentCartUI() {
    const list = document.getElementById('modal-cart-items-list');
    const subtotalEl = document.getElementById('modal-bill-subtotal');
    const totalEl = document.getElementById('modal-bill-total');
    if (!list) return;
    list.innerHTML = '';

    const keys = Object.keys(studentCart);
    if (!keys.length) {
        list.innerHTML = '<div class="empty-cart text-center text-muted p-4"><i class="ph ph-shopping-cart" style="font-size: 2rem;"></i><p>No items selected yet.</p></div>';
        if (subtotalEl) subtotalEl.textContent = '0.00';
        if (totalEl) totalEl.textContent = '0.00';
        return;
    }

    let subtotal = 0;

    keys.forEach(k => {
        const itemId = Number(k);
        const item = state.posItems.find(i => i.id === itemId);
        if (!item) return;
        const entry = studentCart[itemId];
        const qty = Number(entry?.qty) || 0;
        if (qty <= 0) return;

        const unitPrice = getStudentItemUnitPrice(item, entry.size);
        const lineTotal = unitPrice * qty;
        subtotal += lineTotal;

        const div = document.createElement('div');
        div.className = 'cart-item';
        div.innerHTML = `
            <div class="cart-item-info">
                <div class="cart-item-title">${item.name}${entry.size ? ` (${entry.size})` : ''}</div>
                <div class="cart-item-meta">Qty: ${qty}${unitPrice > 0 ? ` x ₹${unitPrice.toFixed(2)}` : ''}</div>
            </div>
            <div class="cart-item-price">₹${lineTotal.toFixed(2)}</div>
        `;
        list.appendChild(div);
    });

    if (subtotalEl) subtotalEl.textContent = subtotal.toFixed(2);
    if (totalEl) totalEl.textContent = subtotal.toFixed(2);
}

function buildUniformItemsFromStudentCart() {
    const rows = [];
    Object.keys(studentCart).forEach(k => {
        const itemId = Number(k);
        const item = state.posItems.find(i => i.id === itemId);
        if (!item) return;
        const entry = studentCart[itemId];
        if (!entry?.qty) return;

        rows.push({
            item_name: item.name,
            quantity: Number(entry.qty) || 0,
            size: entry.size || null,
        });
    });
    return rows;
}

function buildUniformFieldsFromStudentCart() {
    const fields = {};
    Object.keys(studentCart).forEach(k => {
        const itemId = Number(k);
        const item = state.posItems.find(i => i.id === itemId);
        if (!item) return;
        const entry = studentCart[itemId];
        const dbField = getDbFieldForPosItem(item);
        if (!dbField || !entry?.qty) return;
        fields[dbField] = entry.size ? String(entry.size) : Number(entry.qty);
    });
    return fields;
}

function openAddStudentModal() {
    const form = document.getElementById('add-student-form');
    if (form) form.reset();

    // Dynamically populate the House dropdown based on active school
    const houseSelect = document.getElementById('add-student-house');
    if (houseSelect) {
        houseSelect.innerHTML = '<option value="">Select House</option>';
        
        let houses = [];
        if (state.activeSchool?.id === 'b83340e5-e2ba-46e8-ab63-19f343fd3db3') {
            houses = ['Igneous', 'Ventus', 'Aqua', 'Emerald'];
        } else {
            houses = ['Cosmos', 'Oasis', 'Zenith', 'Platinum'];
        }
        
        houses.forEach(h => {
            const opt = document.createElement('option');
            opt.value = h;
            opt.textContent = h;
            houseSelect.appendChild(opt);
        });
    }
    openModal('add-student-modal');
}

function mapApiStudentToStateStudent(student, fallbackSerial = 1) {
    return {
        id: student.id,
        sNo: student.sr_no || String(fallbackSerial),
        std: student.std || '',
        name: student.student_name || '',
        phone: student.mobile_no || '',
        parent: student.parent_name || '',
        gender: student.gender || '',
        house: student.house || '',
        school_id: student.school_id,
        uniform_data: student,
    };
}

function buildInvoiceCartFromStudentCart() {
    const cart = {};
    const priceById = {};
    const sizeById = {};

    Object.keys(studentCart).forEach(k => {
        const itemId = Number(k);
        const item = state.posItems.find(i => i.id === itemId);
        const entry = studentCart[itemId];
        const qty = Number(entry?.qty) || 0;
        if (!item || qty <= 0) return;

        cart[itemId] = qty;
        const size = String(entry?.size || '').trim();
        if (size) sizeById[itemId] = size;
        priceById[itemId] = getStudentItemUnitPrice(item, size);
    });

    return { cart, priceById, sizeById };
}

function submitAddStudent() {
    if (!state.activeSchool?.id) return;

    const payload = {
        school_id: state.activeSchool.id,
        student_name: document.getElementById('add-student-name')?.value?.trim() || '',
        std: document.getElementById('add-student-class')?.value?.trim() || '',
        gender: document.getElementById('add-student-gender')?.value?.trim() || '',
        house: document.getElementById('add-student-house')?.value?.trim() || '',
        parent_name: document.getElementById('add-student-parent')?.value?.trim() || '',
        mobile_no: document.getElementById('add-student-parent-phone')?.value?.trim() || '',
        uniform_items: [],
    };

    fetch(`${API_BASE}/students`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
        .then(res => res.json())
        .then(data => {
            if (!data.message?.includes('successfully')) {
                showToast(data.message || 'Failed to add student', 'error');
                return;
            }

            const createdStudent = data?.data || null;
            const mappedStudent = createdStudent
                ? mapApiStudentToStateStudent(createdStudent, state.students.length + 1)
                : null;

            if (mappedStudent) {
                const existingIdx = state.students.findIndex(s => String(s.id || '') === String(mappedStudent.id || ''));
                if (existingIdx >= 0) state.students[existingIdx] = mappedStudent;
                else state.students.unshift(mappedStudent);
            }

            closeModal('add-student-modal');
            showToast('Student added successfully');
            fetchStudents({ force: true });
        })
        .catch(err => {
            console.error('handleAddStudent error', err);
            showToast('Connection error while adding student', 'error');
        });
}

function handleAddStudent(e) {
    e.preventDefault();
    submitAddStudent();
}

let currentEditStudentId = null;

function normalizeGenderForSelect(value) {
    const raw = String(value || '').trim().toLowerCase();
    if (raw === 'male') return 'Boy';
    if (raw === 'female') return 'Girl';
    if (raw === 'boy') return 'Boy';
    if (raw === 'girl') return 'Girl';
    if (raw === 'other') return 'Other';
    return '';
}

function editStudent(id) {
    const s = state.students.find(st => st.id === id);
    if (!s) return;

    currentEditStudentId = id;
    document.getElementById('edit-student-name').value = s.name || '';
    document.getElementById('edit-student-class').value = s.std || '';
    document.getElementById('edit-student-gender').value = normalizeGenderForSelect(s.gender);
    document.getElementById('edit-student-parent').value = s.parent || '';
    document.getElementById('edit-student-parent-phone').value = s.phone || '';
    document.getElementById('edit-student-utr').value = s.utr_no || '';

    closeDropdown(id);
    openModal('edit-student-modal');
}

function handleEditStudent(e) {
    e.preventDefault();
    if (!currentEditStudentId) return;

    const payload = {
        student_name: document.getElementById('edit-student-name')?.value?.trim() || '',
        std: document.getElementById('edit-student-class')?.value?.trim() || '',
        gender: document.getElementById('edit-student-gender')?.value?.trim() || '',
        parent_name: document.getElementById('edit-student-parent')?.value?.trim() || '',
        mobile_no: document.getElementById('edit-student-parent-phone')?.value?.trim() || '',
    };

    fetch(`${API_BASE}/students/${currentEditStudentId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
        .then(res => res.json())
        .then(data => {
            if (data.message?.includes('successfully')) {
                closeModal('edit-student-modal');
                showToast('Student updated successfully');
                currentEditStudentId = null;
                fetchStudents();
            } else {
                showToast(data.message || 'Failed to update student', 'error');
            }
        })
        .catch(err => {
            console.error('handleEditStudent error', err);
            showToast('Connection error while updating student', 'error');
        });
}

function openAddParentModal() {
    console.log('openAddParentModal called');
    const form = document.getElementById('add-parent-form');
    if (form) form.reset();

    // Populate student dropdown
    const select = document.getElementById('add-parent-student');
    console.log('select element:', select);
    console.log('state.students:', state.students);

    if (select) {
        select.innerHTML = '<option value="">Select Student</option>';
        if (state.students && state.students.length > 0) {
            state.students.forEach(s => {
                const option = document.createElement('option');
                option.value = s.id;
                option.textContent = `${s.name || 'N/A'} (Std ${s.std || 'N/A'})`;
                select.appendChild(option);
            });
        } else {
            const option = document.createElement('option');
            option.disabled = true;
            option.textContent = 'No students available';
            select.appendChild(option);
        }
    }

    console.log('Opening modal');
    openModal('add-parent-modal');
}

function openEditParentModal(studentId) {
    const student = state.students.find(s => String(s.id) === String(studentId));
    if (!student) {
        showToast('Student record not found.', 'error');
        return;
    }

    openAddParentModal();

    const modalTitle = document.querySelector('#add-parent-modal .modal-header h2, #add-parent-modal h2, #add-parent-modal h3');
    if (modalTitle) modalTitle.textContent = 'Update Parent Details';

    const select = document.getElementById('add-parent-student');
    if (select) select.value = String(student.id);

    const nameInput = document.getElementById('add-parent-name');
    if (nameInput) nameInput.value = student.parent || '';

    const phoneInput = document.getElementById('add-parent-phone');
    if (phoneInput) phoneInput.value = student.phone || '';

    const addrInput = document.getElementById('add-parent-address');
    if (addrInput) addrInput.value = student.address || '';
}

function handleAddParent(e) {
    e.preventDefault();

    const studentId = document.getElementById('add-parent-student')?.value?.trim();
    const parentName = document.getElementById('add-parent-name')?.value?.trim();
    const parentPhone = document.getElementById('add-parent-phone')?.value?.trim();
    const parentAddress = document.getElementById('add-parent-address')?.value?.trim();

    if (!studentId) {
        showToast('Please select a student', 'error');
        return;
    }

    const payload = {
        parent_name: parentName || '',
        mobile_no: parentPhone || '',
        address: parentAddress || '',
    };

    fetch(`${API_BASE}/students/${studentId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
        .then(res => res.json())
        .then(data => {
            if (data.message?.includes('successfully')) {
                const target = state.students.find(s => String(s.id) === String(studentId));
                if (target) {
                    target.parent = payload.parent_name;
                    target.phone = payload.mobile_no;
                    target.address = payload.address;
                    if (target.uniform_data) {
                        target.uniform_data.parent_name = payload.parent_name;
                        target.uniform_data.mobile_no = payload.mobile_no;
                        target.uniform_data.address = payload.address;
                    }
                }
                closeModal('add-parent-modal');
                showToast('Parent details updated successfully');
                renderParentsTable();
                renderStudentsTable(document.getElementById('search-student')?.value || '');
                fetchStudents({ force: true });
            } else {
                showToast(data.message || 'Failed to update parent details', 'error');
            }
        })
        .catch(err => {
            console.error('handleAddParent error', err);
            showToast('Connection error while updating parent details', 'error');
        });
}

function setupBillingView() {
    const s = state.activeBillingStudent;
    if (!s) return;

    document.getElementById('bill-student-name').textContent = s.name || '-';
    document.getElementById('bill-student-std').textContent = `Std ${s.std || '-'}`;
    document.getElementById('bill-parent-name').textContent = s.parent || '-';
    document.getElementById('bill-student-phone').textContent = s.phone || '-';
    document.getElementById('bill-student-house').textContent = s.house || '-';

    document.getElementById('search-items').value = '';
    const fullSetCb = document.getElementById('full-uniform-set-checkbox');
    if (fullSetCb) {
        fullSetCb.checked = true;
        toggleFullUniformSet(true);
    } else {
        renderPOSItems('');
        updateCartUI();
    }

    const prevPaid = (state.invoices || []).filter(inv =>
        String(inv?.student_id || '') === String(s.id) && String(inv?.status || '').toLowerCase() === 'paid'
    );
    if (prevPaid.length > 0) {
        const boughtItems = new Set();
        prevPaid.forEach(inv => (inv.items || []).forEach(it => {
            if (it?.item_name || it?.dress) boughtItems.add(it.item_name || it.dress);
        }));
        const listStr = boughtItems.size ? ` (${Array.from(boughtItems).join(', ')})` : '';
        showToast(`Note: ${s.name} already has ${prevPaid.length} paid bill(s)${listStr}.`, 'warning');
    }
}

function startBillingForStudent(studentId) {
    const student = state.students.find(s => s.id === studentId);
    if (!student) return;

    state.activeBillingStudent = student;
    persistActiveBillingStudentSession(student.id);
    // CLEAR all caches - fetch fresh data from database
    state.billingPriceByItemId = {};
    state.billingSizeByItemId = {};
    state.cart = {};
    state.pendingItems.clear();
    // Reset payment mode and button states using the helper function
    setPaymentMode('cash');

    const checkbox = document.getElementById('full-uniform-set-checkbox');
    if (checkbox) checkbox.checked = false;

    // Fetch fresh invoice data from database (no local cache used)
    // Show loading overlay to block UI until draft data is fully loaded
    showLoadingOverlay('Loading billing data...', 'Please wait while we fetch student data');
    fetch(`${API_BASE}/create-invoice/${studentId}`)
        .then(res => res.json())
        .then(data => {
            const items = Array.isArray(data?.items) ? data.items : [];
            const serverCart = {};
            const studentGenderToken = getGenderToken(student.gender);

            items.forEach(line => {
                const key = normalizeItemKey(line.dress || '');
                let item = state.posItems.find(p => normalizeItemKey(p.name) === key);
                if (!item && key === 'shirt') {
                    item = pickGenderSpecificShirtItem(state.posItems, studentGenderToken);
                }
                if (!item) return;

                const qty = Number(line.quantity) || 0;
                if (qty > 0) serverCart[item.id] = qty;
                if (line.size && line.size !== '-') state.billingSizeByItemId[item.id] = String(line.size);
                state.billingPriceByItemId[item.id] = Number(line.unit_price) || 0;
            });

            // Use fresh database data only
            state.cart = serverCart;

            renderPOSItems(document.getElementById('search-items')?.value || '');
            updateCartUI();
            hideLoadingOverlay();
        })
        .catch(err => {
            console.error('Failed to load invoice from database:', err);
            showToast('Failed to load billing data', 'error');
            hideLoadingOverlay();
        });

    switchNav('billing-pos');
}

function renderPOSItems(filterText = '') {
    const grid = document.getElementById('pos-items-grid');
    if (!grid) return;
    grid.innerHTML = '';

    if (!state.posItems.length) {
        grid.innerHTML = '<div class="empty-cart text-center text-muted p-4"><p>No products configured in uniform_prices.</p></div>';
        return;
    }

    const lower = String(filterText || '').toLowerCase();
    const billingGenderToken = getGenderToken(state.activeBillingStudent?.gender || '');
    const filtered = state.posItems
        .filter(item => item.name.toLowerCase().includes(lower))
        .filter(item => shouldShowItemForGender(item, billingGenderToken));

    sortPosItems(filtered, billingGenderToken).forEach(item => {
        const qty = state.cart[item.id] || 0;
        const selectedSize = state.billingSizeByItemId[item.id] || '';
        const storedPrice = getBillingUnitPrice(item.id);
        const unitPrice = storedPrice > 0 ? storedPrice : getBillingStudentUnitPrice(item, selectedSize);
        if (unitPrice > 0 && storedPrice <= 0) {
            state.billingPriceByItemId[item.id] = unitPrice;
        }
        const card = document.createElement('div');
        card.className = 'product-card';
        const sizes = item.sizes?.length ? item.sizes : ['XS', 'S', 'M', 'L', 'XL'];
        const options = sizes.map(s => `<option value="${s}">${s}</option>`).join('');

        card.innerHTML = `
            <div class="product-image">${renderProductIconMarkup(item)}</div>
            <div class="product-info">
                <div class="product-title">${getDisplayItemName(item)}</div>
                <div class="product-price">₹${Number(unitPrice || 0).toFixed(2).replace(/\.00$/, '')}</div>
                <div class="size-select-container mt-2">
                    <select class="size-select" onchange="updateItemSize(${item.id}, this.value)">
                        <option value="">Size</option>
                        ${options}
                    </select>
                </div>
                <div class="qty-controls mt-2">
                    <button class="qty-btn" onclick="updateItemQty(${item.id}, -1)"><i class="ph ph-minus"></i></button>
                    <span class="qty-display">${qty}</span>
                    <button class="qty-btn" onclick="updateItemQty(${item.id}, 1)"><i class="ph ph-plus"></i></button>
                </div>
            </div>
        `;
        grid.appendChild(card);
        const select = card.querySelector('.size-select');
        if (select && state.billingSizeByItemId[item.id]) select.value = state.billingSizeByItemId[item.id];
    });
}

function toggleFullUniformSet(checked) {
    if (!state.activeBillingStudent) return;

    if (!checked) {
        state.cart = {};
        state.billingPriceByItemId = {};
        renderPOSItems(document.getElementById('search-items')?.value || '');
        updateCartUI();
        return;
    }

    const billingGenderToken = getGenderToken(state.activeBillingStudent?.gender || '');

    state.cart = {};

    state.posItems.forEach(item => {
        // Only include items that are visible/applicable for this student's standard & gender
        if (!shouldShowItemForGender(item, billingGenderToken)) return;

        const key = normalizeItemKey(item.name);
        let qty = 0;

        // Shirt – 2
        if (key.includes('shirt') && !key.includes('tshirt') && !key.includes('t_shirt')) {
            qty = 2;
        }
        // Pant – 2 (or Skirt / Pina for girls std 1-7)
        else if ((key.includes('pant') && !key.includes('track')) || key.includes('skirt') || key.includes('pina')) {
            qty = 2;
        }
        // Blazer – 1
        else if (key === 'blazer') {
            qty = 1;
        }
        // Tie – 1
        else if (key === 'tie') {
            qty = 1;
        }
        // Belt – 1
        else if (key === 'belt') {
            qty = 1;
        }
        // Socks – 2
        else if (key.includes('socks') && !key.includes('pt')) {
            qty = 2;
        }
        // Sweater – 1
        else if (key === 'sweater') {
            qty = 1;
        }
        // School Bag – 1
        else if (key === 'schoolbag' || key === 'bag' || key === 'school_bag') {
            qty = 1;
        }
        // T-Shirt – 2
        else if (key === 'tshirt' || key === 't_shirt') {
            qty = 2;
        }
        // Bow 2nos – 1
        else if (key === 'bow2nos' || key === 'bow' || key === 'bow_2nos') {
            qty = 1;
        }

        if (qty > 0) {
            state.cart[item.id] = qty;
            // Resolve unit price
            const selectedSize = state.billingSizeByItemId[item.id] || '';
            const resolved = getBillingStudentUnitPrice(item, selectedSize);
            if (resolved > 0) {
                state.billingPriceByItemId[item.id] = resolved;
            }
        }
    });

    renderPOSItems(document.getElementById('search-items')?.value || '');
    updateCartUI();
}

window.toggleFullUniformSet = toggleFullUniformSet;

function updateItemQty(itemId, change) {
    const checkbox = document.getElementById('full-uniform-set-checkbox');
    if (checkbox) checkbox.checked = false;

    const current = Number(state.cart[itemId] || 0);
    const next = current + change;
    if (next <= 0) {
        delete state.cart[itemId];
        delete state.billingPriceByItemId[itemId];
    } else {
        state.cart[itemId] = next;
        // Set the price when item is first added to cart.
        // Prefer student-specific database mapping over generic default averages.
        if (!state.billingPriceByItemId[itemId]) {
            const item = state.posItems.find(i => i.id === itemId);
            if (item) {
                const selectedSize = state.billingSizeByItemId[itemId] || '';
                const resolved = getBillingStudentUnitPrice(item, selectedSize);
                if (resolved > 0) {
                    state.billingPriceByItemId[itemId] = resolved;
                }
            }
        }
    }

    renderPOSItems(document.getElementById('search-items')?.value || '');
    updateCartUI();
}

function updateItemSize(itemId, size) {
    const normalized = String(size || '').trim();
    if (!normalized) {
        delete state.billingSizeByItemId[itemId];
    } else {
        state.billingSizeByItemId[itemId] = normalized;
    }

    // Recompute unit price for this item based on selected size and active student
    const item = state.posItems.find(i => i.id === itemId);
    if (item) {
        const resolved = getBillingStudentUnitPrice(item, normalized || '');
        if (resolved > 0) state.billingPriceByItemId[itemId] = resolved;
    }

    renderPOSItems(document.getElementById('search-items')?.value || '');
    updateCartUI();
}

function togglePendingItem(itemId) {
    if (state.pendingItems.has(itemId)) {
        state.pendingItems.delete(itemId);
    } else {
        state.pendingItems.add(itemId);
    }
    updateCartUI();
}

function updateItemShippedQty(itemId, totalQty, newValue) {
    const shipped = Math.max(0, Math.min(totalQty, parseInt(newValue) || 0));
    const pending = totalQty - shipped;
    state.billingShippedQtyByItemId[itemId] = shipped;
    state.billingPendingQtyByItemId[itemId] = pending;
    updateCartUI();
}

function updateItemPendingQty(itemId, totalQty, newValue) {
    const pending = Math.max(0, Math.min(totalQty, parseInt(newValue) || 0));
    const shipped = totalQty - pending;
    state.billingShippedQtyByItemId[itemId] = shipped;
    state.billingPendingQtyByItemId[itemId] = pending;
    updateCartUI();
}

function updateCartUI() {
    const list = document.getElementById('cart-items-list');
    if (!list) return;
    list.innerHTML = '';

    let subtotal = 0;
    const keys = Object.keys(state.cart);

    if (!keys.length) {
        list.innerHTML = '<div class="empty-cart text-center text-muted p-4"><i class="ph ph-shopping-cart" style="font-size: 2rem;"></i><p>No items selected yet.</p></div>';
    } else {
        keys.forEach(k => {
            const itemId = Number(k);
            const item = state.posItems.find(i => i.id === itemId);
            if (!item) return;

            const qty = Number(state.cart[itemId] || 0);
            const unitPrice = getBillingUnitPrice(itemId);
            const lineTotal = unitPrice * qty;
            subtotal += lineTotal;
            const size = state.billingSizeByItemId[itemId];
            const isPending = state.pendingItems.has(itemId);
            
            // Get shipped/pending quantities, defaulting based on is_pending flag
            let qtyShipped = state.billingShippedQtyByItemId[itemId];
            let qtyPending = state.billingPendingQtyByItemId[itemId];
            if (qtyShipped === undefined || qtyPending === undefined) {
                qtyShipped = isPending ? 0 : qty;
                qtyPending = isPending ? qty : 0;
            }

            const div = document.createElement('div');
            div.className = `cart-item ${isPending ? 'pending-item' : ''}`;
            div.style.opacity = isPending ? '0.7' : '1';
            div.style.backgroundColor = isPending ? '#fff3cd' : 'transparent';
            div.style.padding = '8px';
            div.style.borderRadius = '4px';
            div.style.borderLeft = isPending ? '4px solid #ff9800' : 'none';
            div.innerHTML = `
                <div class="cart-item-info">
                    <div class="cart-item-title">${getDisplayItemName(item)}${size ? ` (${size})` : ''} ${isPending ? '<span style="color:#ff9800; font-size:0.8em; margin-left:8px;">PENDING</span>' : ''}</div>
                    <div class="cart-item-meta">₹${unitPrice.toFixed(2)} × ${qty}</div>
                    <div class="cart-item-split" style="font-size: 0.85em; margin-top: 4px; color: #666;">
                        <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 4px;">
                            <label style="display: flex; flex-direction: column; gap: 2px;">
                                <input type="number" min="0" value="${qty}" disabled
                                    style="width: 100%; padding: 4px; border: 1px solid #ddd; border-radius: 3px; background-color: #f5f5f4; text-align: center;">
                            </label>
                            <label style="display: flex; flex-direction: column; gap: 2px;">
                                <input type="number" min="0" max="${qty}" value="${qtyPending}" 
                                    onchange="updateItemPendingQty(${itemId}, ${qty}, this.value)" 
                                    style="width: 100%; padding: 4px; border: 1px solid #ddd; border-radius: 3px; text-align: center;">
                            </label>
                        </div>
                    </div>
                </div>
                <div class="flex-between" style="gap: 8px; margin-top: 8px;">
                    <div class="cart-item-price">₹${lineTotal.toFixed(2)}</div>
                </div>
            `;
            list.appendChild(div);
        });
    }

    state.cartTotal = subtotal;
    const sub = document.getElementById('bill-subtotal');
    const total = document.getElementById('bill-total');
    if (sub) sub.textContent = subtotal.toFixed(2);
    if (total) total.textContent = subtotal.toFixed(2);
}

function persistInvoice(status, paymentMode, utrNo) {
    if (!state.activeBillingStudent?.id) {
        return Promise.resolve({ ok: false, message: 'No active student selected.' });
    }

    const invoiceItems = Object.keys(state.cart).map((k) => {
        const itemId = Number(k);
        const item = state.posItems.find(p => p.id === itemId);
        const quantity = Number(state.cart[itemId] || 0);
        const unitPrice = getBillingUnitPrice(itemId);
        // Default to empty string '' to precisely match PostgreSQL trigger logic for unsized items like Pina
        const size = state.billingSizeByItemId[itemId] || '';
        const isPending = state.pendingItems.has(itemId);
        
        // Get shipped/pending quantities
        let quantityShipped = state.billingShippedQtyByItemId[itemId];
        let quantityPending = state.billingPendingQtyByItemId[itemId];
        if (quantityShipped === undefined || quantityPending === undefined) {
            quantityShipped = isPending ? 0 : quantity;
            quantityPending = isPending ? quantity : 0;
        }

        if (!item || quantity <= 0) return null;
        return {
            item_name: item.name,
            quantity,
            size,
            unit_price: unitPrice,
            is_pending: isPending,
            quantity_shipped: quantityShipped,
            quantity_pending: quantityPending,
        };
    }).filter(Boolean);

    const hasPendingItems = invoiceItems.some(item => item.is_pending);
    const finalStatus = String(status || 'Draft');

    const payload = {
        student_id: state.activeBillingStudent.id,
        school_id: state.activeSchool?.id || null,
        status: finalStatus,
        payment_mode: (paymentMode || 'cash').toLowerCase(),
        items: invoiceItems,
        utr_no: utrNo || null,
        created_by_user_id: state.user?.id || null,
    };

    return fetch(`${API_BASE}/invoices`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
        .then(res => res.json().then(data => ({ statusCode: res.status, data })))
        .then(({ statusCode, data }) => {
            if (statusCode >= 200 && statusCode < 300) {
                const inserted = Array.isArray(data?.data) && data.data.length ? data.data[0] : null;
                const createdItems = Array.isArray(data?.invoice?.items) ? data.invoice.items : [];
                    console.log('[debug] persistInvoice: created invoice id=', inserted?.id, 'createdItemsLen=', createdItems.length);
                if (inserted) {
                    inserted.created_by_username = state.user?.displayName || state.user?.username || state.user?.name || 'Staff';
                    const exists = state.invoices.some(inv => String(inv.id || '') === String(inserted.id || ''));
                    if (!exists) state.invoices.unshift({ ...inserted, items: createdItems });
                    cacheInvoiceItems(inserted.id, createdItems);
                }

                const lines = createdItems;
                lines.forEach(line => {
                    const key = normalizeItemKey(line.dress || '');
                    const item = state.posItems.find(p => normalizeItemKey(p.name) === key);
                    if (!item) return;
                    state.billingPriceByItemId[item.id] = Number(line.unit_price) || 0;
                    if (line.size && line.size !== '-') state.billingSizeByItemId[item.id] = String(line.size);
                });

                // Clear pending items and cart on success
                state.pendingItems.clear();
                state.cart = {};
                if (state.editingDraftInvoiceId) {
                    const oldDraftId = state.editingDraftInvoiceId;
                    state.editingDraftInvoiceId = null;
                    fetch(`${API_BASE}/invoices/${encodeURIComponent(oldDraftId)}`, { method: 'DELETE' })
                        .finally(() => fetchInvoices({ force: true }));
                }
                if (Array.isArray(data?.warnings) && data.warnings.length) {
                    data.warnings.forEach(w => showToast(w, 'warning'));
                }
                loadStocks();
                renderDashboardOverview();

                return {
                    ok: true,
                    invoiceId: inserted?.id || genId(),
                    invoiceNumber: inserted?.invoice_number,
                    hasPendingItems,
                    items: createdItems,
                };
            }

            return {
                ok: false,
                message: data?.message || 'Failed to store invoice.',
                code: data?.code || null,
                suggestDraft: Boolean(data?.suggest_draft),
                unavailableItems: Array.isArray(data?.unavailable_items) ? data.unavailable_items : [],
            };
        })
        .catch(err => {
            console.error('persistInvoice error', err);
            return { ok: false, message: 'Connection error while storing invoice.' };
        });
}

function toggleUtrField() {
    const mode = document.getElementById('payment-mode-select')?.value;
    const utrField = document.getElementById('utr-field');
    if (!utrField) return;
    if (mode === 'Online') {
        utrField.classList.remove('hidden');
    } else {
        utrField.classList.add('hidden');
        const input = document.getElementById('utr-number-input');
        if (input) input.value = '';
    }
}

function saveAsDraft() {
    if (!Object.keys(state.cart).length) {
        showToast('Cannot save empty draft.', 'error');
        return;
    }
    if (isInvoiceSubmitting) {
        showToast('A save is already in progress.', 'error');
        return;
    }

    hideBillingStockAlert();
    isInvoiceSubmitting = true;
    showLoadingOverlay('Saving draft...', 'Please wait');
    const draftBtn = document.querySelector('[onclick="saveAsDraft()"]');
    if (draftBtn) {
        draftBtn.disabled = true;
        draftBtn.style.opacity = '0.7';
    }

    persistInvoice('Draft').then(result => {
        hideLoadingOverlay();
        isInvoiceSubmitting = false;
        if (draftBtn) {
            draftBtn.disabled = false;
            draftBtn.style.opacity = '1';
        }
        if (!result.ok) {
            showToast(result.message || 'Failed to save draft', 'error');
            return;
        }
        hideBillingStockAlert();
        showToast('Invoice saved as draft (inventory unchanged).');
        updateCartUI();
        showPaperBill(String(result.invoiceId), 'Draft', null, null, result.invoiceNumber, result.items || []);
    }).catch(err => {
        hideLoadingOverlay();
        showToast('Connection error while saving draft', 'error');
        isInvoiceSubmitting = false;
        if (draftBtn) {
            draftBtn.disabled = false;
            draftBtn.style.opacity = '1';
        }
    });
}

function generateInvoice() {
    if (!Object.keys(state.cart).length) {
        showToast('Cannot generate empty bill.', 'error');
        return;
    }
    if (isInvoiceSubmitting) {
        showToast('Invoice generation already in progress.', 'error');
        return;
    }

    hideBillingStockAlert();
    isInvoiceSubmitting = true;
    showLoadingOverlay();
    const btn = document.getElementById('btn-generate-invoice');
    if (btn) {
        btn.disabled = true;
        btn.style.opacity = '0.7';
    }

    const activeBtn = document.querySelector('.payment-mode-section .payment-mode-btn.active');
    const paymentMode = activeBtn ? activeBtn.dataset.mode : (state.paymentMode || 'cash');
    const utrNo = document.getElementById('utr-number-input')?.value?.trim() || '';
    const hasPendingItems = state.pendingItems.size > 0;

    persistInvoice('Paid', paymentMode, utrNo).then(result => {
        hideLoadingOverlay();
        if (!result.ok) {
            const errMsg = result.message || 'Failed to generate invoice';
            const isStockIssue = result.suggestDraft || result.code === 'INSUFFICIENT_STOCK' || result.code === 'NO_STOCK_INVENTORY';
            if (isStockIssue) {
                showBillingStockAlert(errMsg);
                showToast(errMsg, 'error', 7500);
            } else {
                showToast(errMsg, 'error', 4500);
            }
            isInvoiceSubmitting = false;
            if (btn) {
                btn.disabled = false;
                btn.style.opacity = '1';
            }
            return;
        }
        
        hideBillingStockAlert();
        showToast('Invoice generated successfully.');
        
        updateCartUI();
        showPaperBill(String(result.invoiceId), 'Paid', paymentMode, utrNo, result.invoiceNumber, result.items || []);
        fetchInvoices({ force: true });
        loadStocks();
        isInvoiceSubmitting = false;
        if (btn) {
            btn.disabled = false;
            btn.style.opacity = '1';
        }
    }).catch(err => {
        hideLoadingOverlay();
        showToast('Connection error while generating invoice', 'error');
        isInvoiceSubmitting = false;
        if (btn) {
            btn.disabled = false;
            btn.style.opacity = '1';
        }
    });
}

function showPaperBill(invoiceId, status, paymentMode, utrNo, invoiceNumber, items = []) {
    const s = state.activeBillingStudent;
    if (!s) return;

    const now = new Date();

    // Resolve the display label
    let displayLabel = String(invoiceNumber || '');
    if (!displayLabel) {
        displayLabel = `INV-${String(invoiceId || 'NA').split('-')[0].toUpperCase()}`;
    }

    setPaperBillText('pb-invoice-id', displayLabel);
    setPaperBillText('pb-date', now.toLocaleDateString('en-IN'));
    setPaperBillText('pb-time', now.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }));
    setPaperBillText('pb-student-name', s.name || '-');
    setPaperBillText('pb-student-std', s.std || '-');
    setPaperBillText('pb-student-roll', s.sNo || '-');
    setPaperBillText('pb-school-name', state.activeSchool?.name || '-');
    setPaperBillText('pb-phone', s.phone || '-');
    setPaperBillText('pb-payment-mode', (paymentMode || 'cash').toUpperCase());
    setPaperBillText('pb-barcode-label', displayLabel);

    let subtotal = 0;
    let idx = 1;
    const rowsHtml = [];
    console.log('[debug] showPaperBill: invoiceId=', invoiceId, 'status=', status, 'itemsLen=', Array.isArray(items)?items.length:0);
    const billItems = Array.isArray(items) && items.length
        ? items
        : Object.keys(state.cart).map(k => {
            const itemId = Number(k);
            const item = state.posItems.find(i => i.id === itemId);
            if (!item) return null;
            return {
                item_name: item.name,
                item_id: itemId,
                quantity: Number(state.cart[itemId] || 0),
                unit_price: getBillingUnitPrice(itemId),
                is_pending: state.pendingItems.has(itemId),
                size: state.billingSizeByItemId[itemId] || ''
            };
        }).filter(Boolean);

    billItems.forEach((line) => {
        const { quantity, qtyShipped, qtyPending, isPending } = getPaperBillDisplayQuantities(line, Number(line?.quantity || 0));
        const unitPrice = Number(line?.unit_price || 0);
        const lineTotal = quantity * unitPrice;
        subtotal += lineTotal;
        const pendingDisplay = `<span style="color: ${qtyPending > 0 ? '#d32f2f' : '#2e7d32'}; font-weight: bold;">${qtyPending}</span>`;
        
        const sizeVal = String(line?.size || '').trim();
        const sizePrefix = (sizeVal && sizeVal !== '-') ? `[Size: ${sizeVal}] ` : '';

        rowsHtml.push(`
            <tr>
            <td style="text-align:center">${idx}</td>
            <td>${sizePrefix}${getDisplayItemName(line?.item_name || line?.dress || '-', s.std)}</td>
            <td style="text-align:center; font-weight: bold;">${pendingDisplay}</td>
            <td style="text-align:center; font-weight: bold;">${quantity}</td>
            <td style="text-align:right">₹${unitPrice.toFixed(2)}</td>
            <td style="text-align:right">₹${lineTotal.toFixed(2)}</td>
            </tr>
        `);
        idx += 1;
    });
    setPaperBillRows(rowsHtml.join(''));

    const grand = subtotal;

    setPaperBillText('pb-subtotal', `₹${subtotal.toFixed(2)}`);
    setPaperBillText('pb-total', `₹${grand.toFixed(2)}`);
    setPaperBillText('pb-amount-words', `Rupees ${Math.round(grand)} Only`);

    // Prefer deriving display status from items: if any pending, show DRAFT
    const anyPending = billItems.some(it => getPaperBillDisplayQuantities(it).qtyPending > 0);
    const displayStatus = anyPending ? 'DRAFT' : String(status || 'PAID').toUpperCase();
    setPaperBillStatusStamp(displayStatus, displayStatus === 'PAID');

    // Payment mode and UTR
    const resolvedMode = String(paymentMode || 'cash');
    const resolvedUtr = String(utrNo || '').trim();
    setPaperBillUtr(resolvedMode, resolvedUtr);

    openModal('bill-draft-modal');
}

let originalDocumentTitle = document.title;

function getCurrentPaperBillInvoiceNumber() {
    const invoiceEl = document.getElementById('pb-invoice-id');
    const raw = String(invoiceEl?.textContent || '').trim();
    return raw || 'Invoice';
}

function closeBillModal() {
    closeModal('bill-draft-modal');

    const activeTab = localStorage.getItem(STORAGE_ACTIVE_TAB_KEY);
    if (activeTab && activeTab !== 'billing-pos') {
        switchNav(activeTab);
        return;
    }

    const orderedStudents = getStudentsInWorkOrder();
    const currentStudentId = String(state.activeBillingStudent?.id || '');
    const currentIndex = orderedStudents.findIndex((s) => String(s.id || '') === currentStudentId);
    const nextStudent = currentIndex >= 0 && currentIndex < (orderedStudents.length - 1)
        ? orderedStudents[currentIndex + 1]
        : null;

    if (nextStudent?.id) {
        state.activeBillingStudent = nextStudent;
        persistActiveBillingStudentSession(nextStudent.id);
        pendingStudentFocusId = String(nextStudent.id);
        // Reset payment mode and button states using the helper function
        setPaymentMode('cash');
    } else if (currentStudentId) {
        persistActiveBillingStudentSession(currentStudentId);
        pendingStudentFocusId = currentStudentId;
    }

    const searchInput = document.getElementById('search-student');
    if (searchInput) searchInput.value = '';

    switchNav('students-list');
}

function printPaperBill() {
    const invoiceNumber = getCurrentPaperBillInvoiceNumber();
    document.title = invoiceNumber;
    window.print();
}

window.addEventListener('afterprint', () => {
    document.title = originalDocumentTitle;
});

function handleLogin(e) {
    e.preventDefault();
    // Read values and log for debugging
    const emailEl = document.getElementById('login-email');
    const pwdEl = document.getElementById('login-password');
    const roleEl = document.getElementById('login-role');
    const emailVal = emailEl ? String(emailEl.value || '').trim() : '';
    const pwdVal = pwdEl ? String(pwdEl.value || '') : '';
    const roleVal = roleEl ? String(roleEl.value || '').trim() : '';

    console.log('[login] submit clicked', { email: emailVal ? '***REDACTED***' : '', role: roleVal });

    // Basic client-side validation to avoid native form reset on some mobile browsers
    if (!roleVal) {
        showToast('Please select a role', 'error');
        if (roleEl) roleEl.focus();
        return;
    }
    if (!emailVal) {
        showToast('Please enter an email', 'error');
        if (emailEl) emailEl.focus();
        return;
    }
    if (!pwdVal) {
        showToast('Please enter a password', 'error');
        if (pwdEl) pwdEl.focus();
        return;
    }

    const payload = { email: emailVal, password: pwdVal, role: roleVal };

    fetch(`${API_BASE}/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
        .then(res => res.json())
        .then(data => {
            console.log('[login] response received:', data);
            if (data.message === 'Login successful') {
                state.user = {
                    id: data.user?.id,
                    displayName: data.user?.name || data.user?.username || data.user?.email || 'User',
                    username: data.user?.username || data.user?.name || data.user?.email || 'User',
                    email: data.user?.email,
                    role: data.user?.role,
                    school_id: data.user?.school_id || null,
                };
                updateTopbarUserInfo();
                persistUserSession();
                showToast('Logged in successfully');

                if (state.user.role === 'viewer') {
                    fetchSchools()
                        .then(() => {
                            const school = state.schools.find(s => String(s.id) === String(state.user.school_id));
                            if (school) {
                                state.activeSchool = school;
                                persistActiveSchoolSession();
                                document.getElementById('active-school-name').textContent = state.activeSchool.name;
                                updateTopbarUserInfo();
                                
                                applyViewerAccess();
                                
                                showView('app-shell');
                                persistActiveTabSession('dashboard');
                                switchNav('dashboard');
                                
                                loadUniformCatalog().finally(() => {
                                    fetchStudents({ force: true });
                                    fetchInvoices({ force: true });
                                });
                            } else {
                                showToast('Error: Assigned school not found.', 'error');
                            }
                        })
                        .catch(err => {
                            console.error('[login] error fetching schools:', err);
                            showToast('Connection error while retrieving school data', 'error');
                        });
                } else {
                    // For other roles (admin/worker), always show school selection after login.
                    fetchSchools()
                        .then(() => {
                            console.log('[login] Login success - showing school selection for all roles');
                            applySchoolSelectionRoleAccess();
                            showView('view-school-select');
                        })
                        .catch(err => {
                            console.error('[login] error fetching schools:', err);
                            // Still show school selection even if fetch fails (could use cached data)
                            applySchoolSelectionRoleAccess();
                            showView('view-school-select');
                        });
                }
            } else {
                console.log('[login] login failed with message:', data.message);
                showToast(data.message || 'Login failed', 'error');
            }
        })
        .catch(err => {
            console.error('[login] network or parse error:', err);
            showToast('Connection error while logging in', 'error');
        });
}

function handleRegister(e) {
    e.preventDefault();

    const role = document.getElementById('register-role').value;
    const school_id = document.getElementById('register-school')?.value || null;

    if (role === 'viewer' && !school_id) {
        showToast('Please select a school restriction for the Viewer role', 'error');
        return;
    }

    const payload = {
        name: document.getElementById('register-name').value,
        email: document.getElementById('register-email').value,
        password: document.getElementById('register-password').value,
        role: role,
        school_id: school_id
    };

    fetch(`${API_BASE}/register`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    })
        .then(res => res.json())
        .then(data => {
            if (data.message?.includes('successfully')) {
                showToast('Registration successful');
                closeModal('register-modal');
                document.getElementById('register-form').reset();
                document.getElementById('register-school-group')?.classList.add('hidden');
            } else {
                showToast(data.message || 'Registration failed', 'error');
            }
        })
        .catch(err => {
            console.error('handleRegister error', err);
            showToast('Connection error while registering', 'error');
        });
}

function handleAddSchool(e) {
    e.preventDefault();

    if (!isAdminUser()) {
        showToast('Only admin can add school.', 'error');
        return;
    }

    const file = document.getElementById('school-excel-file')?.files?.[0];
    if (!file) {
        showToast('Upload the school pricing file before adding school.', 'error');
        return;
    }

    const lowerName = String(file.name || '').toLowerCase();
    if (!(lowerName.endsWith('.xls') || lowerName.endsWith('.xlsx') || lowerName.endsWith('.csv'))) {
        showToast('Invalid file type. Please upload .xls, .xlsx, or .csv', 'error');
        return;
    }

    const formData = new FormData();
    formData.append('school_name', document.getElementById('add-school-name').value);
    formData.append('address', document.getElementById('add-school-address').value);
    formData.append('contact_person', document.getElementById('add-school-contact-person').value);
    formData.append('contact_person_number', document.getElementById('add-school-phone').value);
    formData.append('academic_year', document.getElementById('add-school-year').value || '2024-2025');
    formData.append('file', file);

    fetch(`${API_BASE}/schools`, { method: 'POST', body: formData })
        .then(async res => ({ status: res.status, data: await res.json() }))
        .then(({ status, data }) => {
            if (data.message?.includes('successfully')) {
                showToast('School added successfully');
                closeModal('add-school-modal');
                document.getElementById('add-school-form').reset();
                const fileInfo = document.getElementById('school-file-info');
                if (fileInfo) fileInfo.classList.add('hidden');
                fetchSchools();
            } else {
                const prefix = status >= 400 ? 'Upload failed: ' : '';
                showToast(prefix + (data.message || 'Failed to add school'), 'error');
            }
        })
        .catch(err => {
            console.error('handleAddSchool error', err);
            showToast('Connection error while adding school', 'error');
        });
}

function mockImportStudents() {
    const file = document.getElementById('bulk-student-file')?.files?.[0];
    if (!file || !state.activeSchool?.id) {
        showToast('Select a file and school first.', 'error');
        return;
    }

    const formData = new FormData();
    formData.append('file', file);
    formData.append('school_id', state.activeSchool.id);

    fetch(`${API_BASE}/students/bulk`, { method: 'POST', body: formData })
        .then(async res => {
            let data = {};
            try {
                data = await res.json();
            } catch (e) {
                data = {};
            }
            return { status: res.status, data };
        })
        .then(({ status, data }) => {
            if (status >= 200 && status < 300 && data.message?.includes('successfully')) {
                showToast(data.message || 'Students imported successfully');
                toggleStudentExcelUpload(false);
                fetchStudents({ force: true });
                switchNav('students-list');
                return;
            }

            const prefix = status >= 400 ? 'Import failed: ' : '';
            showToast(prefix + (data.message || 'Failed to import students'), 'error');
        })
        .catch(err => {
            console.error('mockImportStudents error', err);
            showToast('Connection error while importing students', 'error');
        });
}

function downloadStudentCSVTemplate() {
    const headers = [
        'sr_no', 'school_id', 'std', 'student_name', 'parent_name', 'mobile_no', 'gender',
        'shirt', 'skirt', 'pant', 'pina', 'tie', 'belt', 'socks_house', 'socks_school',
        't_shirt', 'track_pant', 'blazer', 'hair_band', 'house_shoes', 'school_shoes', 'pt_suit'
    ];
    
    const sampleRow = [
        '1',
        state.activeSchool?.id || '8bed2d71-a101-4e02-8e48-36bd435d3895',
        '1',
        'JOHN DOE',
        'SMITH DOE',
        '9876543210',
        'boys',
        '', '', '', '', '', '', '', '', '', '', '', '', '', '', ''
    ];
    
    const csvContent = [
        headers.join(','),
        sampleRow.join(',')
    ].join('\n');
    
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', 'students_upload_template.csv');
    link.style.visibility = 'hidden';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    showToast('Template CSV downloaded successfully.');
}

function toggleDropdown(studentId) {
    document.querySelectorAll('.dropdown').forEach(el => {
        if (el.id !== `dropdown-${studentId}`) el.classList.remove('show', 'dropup');
    });

    const el = document.getElementById(`dropdown-${studentId}`);
    if (!el) return;

    const willShow = !el.classList.contains('show');
    el.classList.remove('dropup');
    if (willShow) {
        const rect = el.getBoundingClientRect();
        if (window.innerHeight - rect.bottom < 120 && rect.top > 140) {
            el.classList.add('dropup');
        }
    }
    el.classList.toggle('show', willShow);
}

function closeDropdown(studentId) {
    const el = document.getElementById(`dropdown-${studentId}`);
    if (el) el.classList.remove('show');
}

function toggleStudentSelection(id, checked) {
    if (!id) return;
    if (checked) state.selectedStudentIds.add(String(id));
    else state.selectedStudentIds.delete(String(id));
}

function toggleSelectAllStudents(checked) {
    const boxes = document.querySelectorAll('#students-table tbody input[type="checkbox"]');
    boxes.forEach(cb => {
        cb.checked = checked;
        const onchange = cb.getAttribute('onchange') || '';
        const match = onchange.match(/'([^']+)'/);
        if (!match?.[1]) return;
        if (checked) state.selectedStudentIds.add(match[1]);
        else state.selectedStudentIds.delete(match[1]);
    });
}

function deleteSelectedStudents() {
    const ids = Array.from(state.selectedStudentIds);
    if (!ids.length) {
        showToast('Select at least one student to delete.', 'error');
        return;
    }

    fetch(`${API_BASE}/students/bulk-delete`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids }),
    })
        .then(res => res.json())
        .then(data => {
            if (data.message?.includes('successfully')) {
                const deletedSet = new Set(ids.map(String));
                state.students = state.students.filter(s => !deletedSet.has(String(s.id)));
                state.selectedStudentIds.clear();
                renderStudentsTable(document.getElementById('search-student')?.value || '');
                renderParentsTable();
                renderDashboardOverview();
                showToast(data.message);
                fetchStudents({ force: true });
                fetchDashboardAnalytics();
            } else {
                showToast(data.message || 'Failed to delete students', 'error');
            }
        })
        .catch(err => {
            console.error('deleteSelectedStudents error', err);
            showToast('Connection error while deleting students', 'error');
        });
}

document.addEventListener('click', (event) => {
    if (!event.target.closest('.dropdown')) {
        document.querySelectorAll('.dropdown').forEach(d => d.classList.remove('show'));
    }
});

function clearAllFrontendCache() {
    // Clear all localStorage data
    localStorage.clear();

    // Clear all sessionStorage data
    sessionStorage.clear();

    // Clear IndexedDB if available
    if (window.indexedDB) {
        try {
            const dbs = window.indexedDB.databases();
            if (dbs && typeof dbs.then === 'function') {
                dbs.then(list => {
                    list.forEach(db => {
                        try {
                            window.indexedDB.deleteDatabase(db.name);
                        } catch (e) {
                            console.warn(`Could not delete IndexedDB: ${db.name}`, e);
                        }
                    });
                }).catch(err => console.warn('Could not list IndexedDB databases', err));
            }
        } catch (e) {
            console.warn('IndexedDB not available', e);
        }
    }

    // Clear all cookies
    document.cookie.split(';').forEach(cookie => {
        const eqPos = cookie.indexOf('=');
        const name = eqPos > -1 ? cookie.substr(0, eqPos).trim() : cookie.trim();
        document.cookie = `${name}=;expires=Thu, 01 Jan 1970 00:00:00 GMT;path=/`;
    });

    // Clear all state data
    state.user = null;
    state.activeSchool = null;
    state.activeBillingStudent = null;
    state.schools = [];
    state.students = [];
    state.invoices = [];
    state.posItems = [];
    state.cart = {};
    state.cartTotal = 0;
    state.billingPriceByItemId = {};
    state.billingSizeByItemId = {};
    state.activeUploadedFileId = null;
    state.selectedStudentIds = new Set();
    state.invoicesCurrentPage = 1;
    state.draftBillsCurrentPage = 1;

    // Clear any global variables with cached data
    if (typeof studentCart !== 'undefined') {
        studentCart = {};
    }
    if (typeof uploadedStudentFilesBySchool !== 'undefined') {
        uploadedStudentFilesBySchool = {};
    }

    console.log('All frontend caches have been cleared.');
}

// Expose cache clearing function globally for manual use
window.clearCache = clearAllFrontendCache;

function initApp() {
    // Restore previous session so refresh does not force login again.
    restoreSessionIfAvailable();


    document.getElementById('login-form')?.addEventListener('submit', handleLogin);
    document.getElementById('register-form')?.addEventListener('submit', handleRegister);

    // Dynamic school list selection listener for registration modal
    const registerRoleEl = document.getElementById('register-role');
    const registerSchoolGroup = document.getElementById('register-school-group');
    const registerSchoolSelect = document.getElementById('register-school');
    
    registerRoleEl?.addEventListener('change', () => {
        if (registerRoleEl.value === 'viewer') {
            registerSchoolGroup?.classList.remove('hidden');
            if (registerSchoolSelect) {
                registerSchoolSelect.innerHTML = '<option value="">Select School</option>';
                if (state.schools && state.schools.length > 0) {
                    state.schools.forEach(school => {
                        const opt = document.createElement('option');
                        opt.value = school.id;
                        opt.textContent = school.name;
                        registerSchoolSelect.appendChild(opt);
                    });
                } else {
                    fetchSchools().then(() => {
                        state.schools.forEach(school => {
                            const opt = document.createElement('option');
                            opt.value = school.id;
                            opt.textContent = school.name;
                            registerSchoolSelect.appendChild(opt);
                        });
                    });
                }
            }
        } else {
            registerSchoolGroup?.classList.add('hidden');
            if (registerSchoolSelect) registerSchoolSelect.value = '';
        }
    });
    document.getElementById('change-password-form')?.addEventListener('submit', handleChangePassword);
    document.getElementById('add-school-form')?.addEventListener('submit', handleAddSchool);
    document.getElementById('add-student-form')?.addEventListener('submit', handleAddStudent);
    document.getElementById('edit-student-form')?.addEventListener('submit', handleEditStudent);
    document.getElementById('add-parent-form')?.addEventListener('submit', handleAddParent);

    document.querySelectorAll('.sidebar-nav .nav-item').forEach(el => {
        el.addEventListener('click', (e) => {
            e.preventDefault();
            const target = el.getAttribute('data-target');
            if (target) switchNav(target);
        });
    });

    document.getElementById('search-student')?.addEventListener('input', debounce((e) => renderStudentsTable(e.target.value || '', true)));
    document.getElementById('search-shoes-student')?.addEventListener('input', debounce((e) => renderShoesStudentsTable(e.target.value || '', true)));
    document.getElementById('search-billing-student')?.addEventListener('input', debounce(() => fetchInvoices({ force: true, page: 1 }), 250));
    document.getElementById('search-items')?.addEventListener('input', debounce((e) => renderPOSItems(e.target.value || '')));
    document.getElementById('search-items-student')?.addEventListener('input', debounce((e) => renderStudentPOSItems(e.target.value || '')));

    const invoiceFilter = document.getElementById('invoice-status-filter');
    const billingInvoiceFilter = document.getElementById('billing-invoice-status-filter');
    if (invoiceFilter) invoiceFilter.value = state.invoiceStatusFilter;
    if (billingInvoiceFilter) billingInvoiceFilter.value = state.invoiceStatusFilter;


    document.getElementById('school-excel-file')?.addEventListener('change', (e) => {
        const file = e.target.files?.[0];
        const info = document.getElementById('school-file-info');
        const name = document.getElementById('school-file-name');
        if (!file || !info || !name) return;
        name.textContent = file.name;
        info.classList.remove('hidden');
    });

    document.getElementById('bulk-student-file')?.addEventListener('change', (e) => {
        const file = e.target.files?.[0];
        const disp = document.getElementById('bulk-file-display');
        const name = document.getElementById('bulk-file-name');
        if (!file || !disp || !name) return;
        name.textContent = file.name;
        disp.classList.remove('hidden');
    });

    document.getElementById('stock-file-input')?.addEventListener('change', (e) => {
        const file = e.target.files?.[0];
        const disp = document.getElementById('stock-file-display');
        const name = document.getElementById('stock-file-name');
        if (!file || !disp || !name) return;
        name.textContent = file.name;
        disp.classList.remove('hidden');
    });

    document.getElementById('shoe-file-input')?.addEventListener('change', (e) => {
        const file = e.target.files?.[0];
        const disp = document.getElementById('shoe-file-display');
        const name = document.getElementById('shoe-file-name');
        if (!file || !disp || !name) return;
        name.textContent = file.name;
        disp.classList.remove('hidden');
    });

    // Restore sidebar collapsed state
    try {
        if (localStorage.getItem('sut_sidebar_collapsed') === '1') {
            toggleSidebar(true);
        }
    } catch (e) {}

    // Background real-time auto-refresh every 8 seconds (skips active POS editing & open modals)
    if (!window.__suarcheAutoRefreshTimer) {
        window.__suarcheAutoRefreshTimer = setInterval(() => {
            const shell = document.getElementById('app-shell');
            if (!shell || shell.classList.contains('hidden')) return;
            if (!state.activeSchool?.id) return;
            const onBillingPos = !document.getElementById('subview-billing-pos')?.classList.contains('hidden');
            const hasOpenModal = document.querySelector('.modal:not(.hidden)');
            if (onBillingPos || hasOpenModal) return;

            fetchStudents({ force: true });
            fetchInvoices({ force: true });
            loadStocks();
        }, 8000);
    }

    // Initialize browser history routing state and popstate listener
    if (!history.state) {
        if (state.user?.id) {
            if (state.activeSchool?.id) {
                history.replaceState({
                    viewId: 'app-shell',
                    tabId: state.activeTab || 'dashboard',
                    schoolId: state.activeSchool.id
                }, '', `#tab-${state.activeTab || 'dashboard'}`);
            } else {
                history.replaceState({
                    viewId: 'view-school-select',
                    tabId: null,
                    schoolId: null
                }, '', '#view-school-select');
            }
        } else {
            history.replaceState({
                viewId: 'view-login',
                tabId: null,
                schoolId: null
            }, '', '#view-login');
        }
    }

    window.addEventListener('popstate', (e) => {
        const routeState = e.state;
        if (routeState) {
            const { viewId, tabId, schoolId } = routeState;
            
            // 1. If not logged in, force view-login
            if (!state.user?.id) {
                showView('view-login', false);
                return;
            }
            
            // 2. Restore active school if needed
            if (schoolId) {
                if (!state.activeSchool || String(state.activeSchool.id) !== String(schoolId)) {
                    const foundSchool = (state.schools || []).find(s => String(s.id) === String(schoolId));
                    if (foundSchool) {
                        state.activeSchool = foundSchool;
                        persistActiveSchoolSession();
                        const activeSchoolNameEl = document.getElementById('active-school-name');
                        if (activeSchoolNameEl) activeSchoolNameEl.textContent = foundSchool.name;
                        updateTopbarUserInfo();
                        document.querySelectorAll('.admin-only').forEach(el => el.classList.remove('hidden'));
                        updateShoesSectionVisibility();
                        loadUniformCatalog().finally(() => {
                            fetchStudents({ force: true });
                            fetchInvoices({ force: true });
                        });
                    }
                }
            } else {
                state.activeSchool = null;
                persistActiveSchoolSession();
            }
            
            // 3. Render appropriate view/tab
            if (viewId) {
                showView(viewId, false);
            }
            if (viewId === 'app-shell' && tabId) {
                switchNav(tabId, false);
            }
        } else {
            // Fallback for initial state (e.g. no state in history)
            if (!state.user?.id) {
                showView('view-login', false);
            } else if (!state.activeSchool?.id) {
                showView('view-school-select', false);
            } else {
                showView('app-shell', false);
                switchNav(state.activeTab || 'dashboard', false);
            }
        }
    });
}

// ==================== STOCKS MANAGEMENT ====================

function uploadStocks() {
    const file = document.getElementById('stock-file-input')?.files?.[0];
    if (!file || !state.activeSchool?.id) {
        showToast('Select a file and ensure school is selected first.', 'error');
        return;
    }

    const lowerName = String(file.name || '').toLowerCase();
    if (!lowerName.endsWith('.csv')) {
        showToast('Stock upload supports CSV only. Please save your XLS/XLSX file as .csv first.', 'error');
        return;
    }

    const btn = document.getElementById('btn-upload-stocks');
    if (btn) btn.disabled = true;

    const formData = new FormData();
    formData.append('file', file);
    formData.append('school_id', state.activeSchool.id);

    fetch(`${API_BASE}/stocks/upload`, { method: 'POST', body: formData })
        .then(async res => {
            let data = {};
            try {
                data = await res.json();
            } catch (e) {
                data = {};
            }
            return { status: res.status, data };
        })
        .then(({ status, data }) => {
            if (btn) btn.disabled = false;

            if (status >= 200 && status < 300 && data.success) {
                showToast(data.message || `Successfully uploaded ${data.count || 0} stock records`);
                // Clear file input
                document.getElementById('stock-file-input').value = '';
                document.getElementById('stock-file-display').classList.add('hidden');
                // Reload stocks table
                loadStocks();
                return;
            }

            const prefix = status >= 400 ? 'Upload failed: ' : '';
            showToast(prefix + (data.error || data.message || 'Failed to upload stocks'), 'error');
        })
        .catch(err => {
            if (btn) btn.disabled = false;
            console.error('uploadStocks error', err);
            showToast('Connection error while uploading stocks', 'error');
        });
}

function loadStocks() {
    if (!state.activeSchool?.id) {
        return;
    }

    fetch(`${API_BASE}/stocks?school_id=${encodeURIComponent(state.activeSchool.id)}`)
        .then(res => res.json())
        .then(data => {
            if (data.success && Array.isArray(data.stocks)) {
                // Store stocks in state for later use
                state.stocks = data.stocks || [];
                renderStocksTable();
                renderDashboardOverview();
            } else {
                state.stocks = [];
                renderStocksTable();
                renderDashboardOverview();
            }
        })
        .catch(err => {
            console.error('loadStocks error', err);
            state.stocks = [];
            renderStocksTable();
        });
}

function renderStocksTable() {
    const table = document.getElementById('stocks-table')?.querySelector('tbody');
    const emptyMsg = document.getElementById('empty-stocks');

    if (!table || !emptyMsg) return;

    table.innerHTML = '';

    const paginationControls = document.getElementById('stocks-pagination');
    const pageInfo = document.getElementById('stocks-page-info');
    const btnPrev = document.getElementById('btn-prev-stocks-page');
    const btnNext = document.getElementById('btn-next-stocks-page');

    if (!state.stocks || state.stocks.length === 0) {
        emptyMsg.classList.remove('hidden');
        if (paginationControls) paginationControls.style.display = 'none';
        return;
    }

    emptyMsg.classList.add('hidden');

    // Group strictly by item + size
    const grouped = new Map();
    (state.stocks || []).forEach((stock) => {
        const item = String(stock.item ?? '-').trim() || '-';
        const size = String(stock.size ?? '-').trim() || '-';
        const key = `${item.toLowerCase()}__${size.toLowerCase()}`;
        const qty = Number(stock.stock ?? 0) || 0;
        const gender = String(stock.gender ?? '').trim().toLowerCase();
        const standard = String(stock.standard ?? '').trim();

        if (!grouped.has(key)) {
            grouped.set(key, { 
                item, 
                size, 
                isUnisexNewSchool: !standard, 
                boyStock: 0, 
                girlStock: 0, 
                totalStock: 0,
                stocksList: []
            });
        }

        const entry = Math.max ? grouped.get(key) : null || grouped.get(key);
        if (gender === 'boy') {
            entry.boyStock = qty;
        } else if (gender === 'girl') {
            entry.girlStock = qty;
        }
        entry.totalStock += qty;
        entry.stocksList.push(qty);
    });

    const isNewSchool = state.activeSchool?.id === 'b83340e5-e2ba-46e8-ab63-19f343fd3db3';

    const rows = Array.from(grouped.values()).map(entry => {
        let stockVal = 0;
        if (isNewSchool) {
            // For the new school, the stock is shared by size across all standards and genders.
            // Take the maximum of all recorded stock values (which are synchronized to the same stock count)
            stockVal = entry.stocksList.length > 0 ? Math.max(...entry.stocksList) : 0;
        } else if (entry.isUnisexNewSchool) {
            // For unisex items with empty standard, the stock was duplicated for boy and girl.
            // Take Math.min to avoid double counting, falling back to whichever is non-zero if one is 0.
            if (entry.boyStock > 0 && entry.girlStock > 0) {
                stockVal = Math.min(entry.boyStock, entry.girlStock);
            } else {
                stockVal = Math.max(entry.boyStock, entry.girlStock);
            }
        } else {
            // For regular schools, sum the stocks of separate gendered records
            stockVal = entry.totalStock;
        }
        return {
            item: entry.item,
            size: entry.size,
            stock: stockVal
        };
    });

    // Sort by Item alphabetically, then by Size numerically/alphabetically
    rows.sort((a, b) => {
        const itemCmp = a.item.localeCompare(b.item);
        if (itemCmp !== 0) return itemCmp;
        
        const parseSize = (s) => {
            const val = parseInt(s, 10);
            return Number.isNaN(val) ? s : val;
        };
        const sizeA = parseSize(a.size);
        const sizeB = parseSize(b.size);
        if (typeof sizeA === 'number' && typeof sizeB === 'number') {
            return sizeA - sizeB;
        }
        return String(a.size).localeCompare(String(b.size));
    });

    const totalPages = Math.ceil(rows.length / STOCKS_PER_PAGE) || 1;
    if (state.stocksCurrentPage > totalPages) state.stocksCurrentPage = totalPages;
    if (state.stocksCurrentPage < 1) state.stocksCurrentPage = 1;

    const startIndex = (state.stocksCurrentPage - 1) * STOCKS_PER_PAGE;
    const endIndex = Math.min(startIndex + STOCKS_PER_PAGE, rows.length);
    const paginatedRows = rows.slice(startIndex, endIndex);

    if (pageInfo) pageInfo.textContent = `Page ${state.stocksCurrentPage} of ${totalPages}`;
    if (btnPrev) btnPrev.disabled = state.stocksCurrentPage === 1;
    if (btnNext) btnNext.disabled = state.stocksCurrentPage === totalPages;
    if (paginationControls) paginationControls.style.display = rows.length > 0 ? 'flex' : 'none';

    paginatedRows.forEach((stock) => {
        const row = document.createElement('tr');
        row.innerHTML = `
            <td>${stock.item || '-'}</td>
            <td>${stock.size || '-'}</td>
            <td>
                <span class="badge ${stock.stock > 10 ? 'badge-success' : stock.stock > 0 ? 'badge-warning' : 'badge-danger'}">
                    ${stock.stock ?? 0}
                </span>
            </td>
        `;
        table.appendChild(row);
    });
}

function changeStocksPage(delta) {
    state.stocksCurrentPage += delta;
    renderStocksTable();
}

function deleteSchoolStock() {
    if (!state.activeSchool?.id) {
        showToast('Please select a school first.', 'error');
        return;
    }

    if (!confirm(`Are you sure you want to delete the entire stock for ${state.activeSchool.name}? This action cannot be undone.`)) {
        return;
    }

    fetch(`${API_BASE}/stocks/school/${encodeURIComponent(state.activeSchool.id)}`, {
        method: 'DELETE'
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            showToast('All stock for this school deleted successfully.', 'success');
            loadStocks();
        } else {
            showToast(data.message || 'Failed to delete stock', 'error');
        }
    })
    .catch(err => {
        console.error('deleteSchoolStock error', err);
        showToast('Connection error while deleting stock', 'error');
    });
}

function setInvoiceStatusFilter(value) {
    const normalized = String(value || 'all').toLowerCase();
    state.invoiceStatusFilter = ['all', 'paid', 'draft'].includes(normalized) ? normalized : 'all';

    const invoiceSelect = document.getElementById('invoice-status-filter');
    const billingSelect = document.getElementById('billing-invoice-status-filter');
    if (invoiceSelect && invoiceSelect.value !== state.invoiceStatusFilter) invoiceSelect.value = state.invoiceStatusFilter;
    if (billingSelect && billingSelect.value !== state.invoiceStatusFilter) billingSelect.value = state.invoiceStatusFilter;

    state.invoicesCurrentPage = 1;
    fetchInvoices({ force: true, page: 1 }).finally(() => {
        const draftSection = document.getElementById('billing-draft-pending-section');
        if (draftSection) {
            if (state.invoiceStatusFilter === 'draft') {
                draftSection.classList.remove('hidden');
                renderDraftBillsWithPendingItems();
            } else {
                draftSection.classList.add('hidden');
            }
        }
    });
}

// ==================== SHOE STOCKS MANAGEMENT ====================

function uploadShoeStocks() {
    const file = document.getElementById('shoe-file-input')?.files?.[0];
    if (!file || !state.activeSchool?.id) {
        showToast('Select a file and ensure school is selected first.', 'error');
        return;
    }

    const lowerName = String(file.name || '').toLowerCase();
    if (!lowerName.endsWith('.csv')) {
        showToast('Shoe stock upload supports CSV only. Please save your XLS/XLSX file as .csv first.', 'error');
        return;
    }

    const btn = document.getElementById('btn-upload-shoes');
    if (btn) btn.disabled = true;

    const formData = new FormData();
    formData.append('file', file);
    formData.append('school_id', state.activeSchool.id);

    fetch(`${API_BASE}/stocks/shoes/upload`, { method: 'POST', body: formData })
        .then(async res => {
            let data = {};
            try {
                data = await res.json();
            } catch (e) {
                data = {};
            }
            return { status: res.status, data };
        })
        .then(({ status, data }) => {
            if (btn) btn.disabled = false;

            if (status >= 200 && status < 300 && data.success) {
                showToast(data.message || `Successfully uploaded ${data.count || 0} shoe stock records`);
                // Clear file input
                document.getElementById('shoe-file-input').value = '';
                document.getElementById('shoe-file-display').classList.add('hidden');
                // Reload shoes table
                loadShoeStocks();
                return;
            }

            const prefix = status >= 400 ? 'Upload failed: ' : '';
            showToast(prefix + (data.error || data.message || 'Failed to upload shoe stocks'), 'error');
        })
        .catch(err => {
            if (btn) btn.disabled = false;
            console.error('uploadShoeStocks error', err);
            showToast('Connection error while uploading shoe stocks', 'error');
        });
}

function loadShoeStocks() {
    if (!state.activeSchool?.id) {
        return;
    }

    fetch(`${API_BASE}/stocks/shoes?school_id=${encodeURIComponent(state.activeSchool.id)}`)
        .then(res => res.json())
        .then(data => {
            if (data.success && Array.isArray(data.stocks)) {
                state.shoeStocks = data.stocks || [];
                renderShoeStocksTable();
            } else {
                state.shoeStocks = [];
                renderShoeStocksTable();
            }
        })
        .catch(err => {
            console.error('loadShoeStocks error', err);
            state.shoeStocks = [];
            renderShoeStocksTable();
        });
}

function renderShoeStocksTable() {
    const table = document.getElementById('shoes-table')?.querySelector('tbody');
    const emptyMsg = document.getElementById('empty-shoes');

    if (!table || !emptyMsg) return;

    table.innerHTML = '';

    if (!state.shoeStocks || state.shoeStocks.length === 0) {
        emptyMsg.classList.remove('hidden');
        return;
    }

    emptyMsg.classList.add('hidden');

    const sortedShoes = [...state.shoeStocks].sort((a, b) => {
        const itemCmp = String(a.item_name || '').localeCompare(String(b.item_name || ''));
        if (itemCmp !== 0) return itemCmp;
        return String(a.size || '').localeCompare(String(b.size || ''));
    });

    sortedShoes.forEach((shoe) => {
        const row = document.createElement('tr');
        row.innerHTML = `
            <td>${shoe.item_name || '-'}</td>
            <td>${shoe.size || '-'}</td>
            <td>₹${Number(shoe.price || 0).toFixed(2)}</td>
            <td>
                <span class="badge ${shoe.stock > 10 ? 'badge-success' : shoe.stock > 0 ? 'badge-warning' : 'badge-danger'}">
                    ${shoe.stock ?? 0}
                </span>
            </td>
            <td>
                <button class="btn btn-icon text-danger" onclick="deleteShoeStock('${shoe.id}')" title="Delete record" style="padding: 4px; border: none; background: transparent; cursor: pointer;">
                    <i class="ph ph-trash" style="font-size: 1.2rem;"></i>
                </button>
            </td>
        `;
        table.appendChild(row);
    });
}

function deleteShoeStock(itemId) {
    if (!confirm('Are you sure you want to delete this shoe stock record?')) {
        return;
    }

    fetch(`${API_BASE}/stocks/shoes/delete/${itemId}`, { method: 'DELETE' })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                showToast(data.message || 'Shoe stock record deleted successfully');
                loadShoeStocks();
            } else {
                showToast(data.message || 'Failed to delete shoe stock record', 'error');
            }
        })
        .catch(err => {
            console.error('deleteShoeStock error', err);
            showToast('Connection error while deleting shoe stock record', 'error');
        });
}

// ==================== SHOES INVOICING & SUBSECTION SYSTEM ====================

const SHOES_STUDENTS_PER_PAGE = 10;

function switchShoesTab(tabName) {
    state.activeShoesTab = tabName;
    
    // Toggle active classes on tab buttons
    const btnStudents = document.getElementById('btn-tab-shoes-students');
    const btnInvoices = document.getElementById('btn-tab-shoes-invoices');
    
    if (btnStudents && btnInvoices) {
        if (tabName === 'students') {
            btnStudents.className = 'btn btn-primary';
            btnInvoices.className = 'btn btn-outline';
            document.getElementById('shoes-tab-students')?.classList.remove('hidden');
            document.getElementById('shoes-tab-invoices')?.classList.add('hidden');
            renderShoesStudentsTable(document.getElementById('search-shoes-student')?.value || '');
        } else {
            btnStudents.className = 'btn btn-outline';
            btnInvoices.className = 'btn btn-primary';
            document.getElementById('shoes-tab-students')?.classList.add('hidden');
            document.getElementById('shoes-tab-invoices')?.classList.remove('hidden');
            loadShoeInvoices();
        }
    }
}

function renderShoesStudentsTable(filterText = '', resetPage = false) {
    const tbody = document.querySelector('#shoes-students-table tbody');
    const tableWrapper = document.getElementById('shoes-students-table')?.parentElement;
    const empty = document.getElementById('empty-shoes-students');
    const paginationControls = document.getElementById('shoes-students-pagination');
    if (!tbody) return;

    if (resetPage) {
        state.shoesStudentsCurrentPage = 1;
    }

    const lower = String(filterText || '').toLowerCase();
    const filtered = state.students.filter(s =>
        s.name.toLowerCase().includes(lower) ||
        s.std.toLowerCase().includes(lower) ||
        String(s.house || '').toLowerCase().includes(lower)
    );

    tbody.innerHTML = '';

    if (!filtered.length) {
        if (empty) empty.classList.remove('hidden');
        if (tableWrapper) tableWrapper.classList.add('hidden');
        if (paginationControls) paginationControls.style.display = 'none';
        return;
    }

    if (empty) empty.classList.add('hidden');
    if (tableWrapper) tableWrapper.classList.remove('hidden');
    if (paginationControls) paginationControls.style.display = 'flex';

    const totalPages = Math.ceil(filtered.length / SHOES_STUDENTS_PER_PAGE) || 1;
    if (state.shoesStudentsCurrentPage > totalPages) state.shoesStudentsCurrentPage = totalPages;
    if (state.shoesStudentsCurrentPage < 1) state.shoesStudentsCurrentPage = 1;

    const startIndex = (state.shoesStudentsCurrentPage - 1) * SHOES_STUDENTS_PER_PAGE;
    const endIndex = Math.min(startIndex + SHOES_STUDENTS_PER_PAGE, filtered.length);
    const paginated = filtered.slice(startIndex, endIndex);

    const pageInfo = document.getElementById('shoes-students-page-info');
    const btnPrev = document.getElementById('btn-shoes-prev-page');
    const btnNext = document.getElementById('btn-shoes-next-page');

    if (pageInfo) pageInfo.textContent = `Page ${state.shoesStudentsCurrentPage} of ${totalPages}`;
    if (btnPrev) btnPrev.disabled = state.shoesStudentsCurrentPage === 1;
    if (btnNext) btnNext.disabled = state.shoesStudentsCurrentPage === totalPages;

    paginated.forEach(s => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td>#${s.sNo}</td>
            <td><span class="badge badge-outline">${s.std}</span></td>
            <td class="font-medium">${s.name}</td>
            <td>${s.gender || '-'}</td>
            <td>${s.house || '-'}</td>
            <td>${s.phone}</td>
            <td class="text-right">
                <div class="dropdown" id="dropdown-shoes-${s.id}">
                    <button class="dropdown-toggle" onclick="toggleDropdown('shoes-${s.id}')"><i class="ph ph-dots-three"></i></button>
                    <div class="dropdown-menu">
                        <button class="dropdown-item" onclick="openCreateShoeInvoiceModal('${s.id}')">
                            <i class="ph ph-receipt" style="margin-right: .5rem;"></i> Create Shoe Invoice
                        </button>
                    </div>
                </div>
            </td>
        `;
        tbody.appendChild(tr);
    });
}

function changeShoesStudentsPage(delta) {
    state.shoesStudentsCurrentPage += delta;
    renderShoesStudentsTable(document.getElementById('search-shoes-student')?.value || '');
}

function openCreateShoeInvoiceModal(studentId) {
    // Close the dropdown first
    const dropdown = document.getElementById(`dropdown-shoes-${studentId}`);
    if (dropdown) dropdown.classList.remove('show');

    const student = state.students.find(s => s.id === studentId);
    if (!student) {
        showToast('Student not found', 'error');
        return;
    }

    // Set modal student references
    document.getElementById('shoe-invoice-student-id').value = studentId;
    document.getElementById('shoe-invoice-student-name').textContent = `Create Shoe Invoice - ${student.name}`;
    
    // Reset quantities to 0
    document.getElementById('shoe-invoice-regular-qty').value = '0';
    document.getElementById('shoe-invoice-regular-pending-qty').value = '0';
    document.getElementById('shoe-invoice-pt-qty').value = '0';
    document.getElementById('shoe-invoice-pt-pending-qty').value = '0';

    // Populate Size Selects from state.shoeStocks
    const regularSizeSelect = document.getElementById('shoe-invoice-regular-size');
    const ptSizeSelect = document.getElementById('shoe-invoice-pt-size');
    
    if (regularSizeSelect) regularSizeSelect.innerHTML = '';
    if (ptSizeSelect) ptSizeSelect.innerHTML = '';

    // Get available sizes for Shoes (Regular Shoes) and PT Shoes
    const regularSizes = state.shoeStocks.filter(s => s.item_name === 'Shoes').map(s => s.size);
    const ptSizes = state.shoeStocks.filter(s => s.item_name === 'PT Shoes').map(s => s.size);

    if (regularSizes.length === 0 && ptSizes.length === 0) {
        showToast('Please upload shoe stock inventory first.', 'warning');
        return;
    }

    // Helper to sort sizes
    const sortSizes = (sizesList) => {
        return [...new Set(sizesList)].sort((a, b) => {
            const lowerA = String(a).toLowerCase().trim();
            const lowerB = String(b).toLowerCase().trim();
            const hasCA = lowerA.endsWith('c');
            const hasCB = lowerB.endsWith('c');
            if (hasCA && !hasCB) return -1;
            if (!hasCA && hasCB) return 1;
            const numA = parseInt(lowerA, 10);
            const numB = parseInt(lowerB, 10);
            if (!isNaN(numA) && !isNaN(numB)) return numA - numB;
            return lowerA.localeCompare(lowerB);
        });
    };

    const sortedRegular = sortSizes(regularSizes);
    const sortedPT = sortSizes(ptSizes);

    if (regularSizeSelect) {
        sortedRegular.forEach(sz => {
            const opt = document.createElement('option');
            opt.value = sz;
            opt.textContent = sz;
            regularSizeSelect.appendChild(opt);
        });
    }

    if (ptSizeSelect) {
        sortedPT.forEach(sz => {
            const opt = document.createElement('option');
            opt.value = sz;
            opt.textContent = sz;
            ptSizeSelect.appendChild(opt);
        });
    }

    // Open modal
    openModal('create-shoe-invoice-modal');

    // Trigger price change logic
    handleRegularShoeSizeChange();
    handlePTShoeSizeChange();
}

function handleRegularShoeSizeChange() {
    const sizeSelect = document.getElementById('shoe-invoice-regular-size');
    const priceLabel = document.getElementById('shoe-invoice-regular-price');
    if (!sizeSelect || !priceLabel) return;

    const selectedSize = sizeSelect.value;
    const record = state.shoeStocks.find(s => s.item_name === 'Shoes' && s.size === selectedSize);
    const price = record ? Number(record.price || 0) : 0.0;

    priceLabel.textContent = `₹${price.toFixed(2)}`;
    priceLabel.setAttribute('data-price', price);

    updateShoeGrandTotal();
}

function handlePTShoeSizeChange() {
    const sizeSelect = document.getElementById('shoe-invoice-pt-size');
    const priceLabel = document.getElementById('shoe-invoice-pt-price');
    if (!sizeSelect || !priceLabel) return;

    const selectedSize = sizeSelect.value;
    const record = state.shoeStocks.find(s => s.item_name === 'PT Shoes' && s.size === selectedSize);
    const price = record ? Number(record.price || 0) : 0.0;

    priceLabel.textContent = `₹${price.toFixed(2)}`;
    priceLabel.setAttribute('data-price', price);

    updateShoeGrandTotal();
}

function changeRegularQuantity(delta) {
    const qtyInput = document.getElementById('shoe-invoice-regular-qty');
    const pendingQtyInput = document.getElementById('shoe-invoice-regular-pending-qty');
    if (!qtyInput) return;

    let qty = parseInt(qtyInput.value, 10) || 0;
    qty = Math.max(0, qty + delta);
    qtyInput.value = qty;

    // Cap pending quantity to new total quantity
    if (pendingQtyInput) {
        let pendingQty = parseInt(pendingQtyInput.value, 10) || 0;
        if (pendingQty > qty) {
            pendingQtyInput.value = qty;
        }
    }

    updateShoeGrandTotal();
}

function changeRegularPendingQuantity(delta) {
    const qtyInput = document.getElementById('shoe-invoice-regular-qty');
    const pendingQtyInput = document.getElementById('shoe-invoice-regular-pending-qty');
    if (!qtyInput || !pendingQtyInput) return;

    const totalQty = parseInt(qtyInput.value, 10) || 0;
    if (totalQty <= 0) return;

    let pendingQty = parseInt(pendingQtyInput.value, 10) || 0;
    pendingQty = Math.max(0, Math.min(totalQty, pendingQty + delta));
    pendingQtyInput.value = pendingQty;
}

function changePTQuantity(delta) {
    const qtyInput = document.getElementById('shoe-invoice-pt-qty');
    const pendingQtyInput = document.getElementById('shoe-invoice-pt-pending-qty');
    if (!qtyInput) return;

    let qty = parseInt(qtyInput.value, 10) || 0;
    qty = Math.max(0, qty + delta);
    qtyInput.value = qty;

    // Cap pending quantity to new total quantity
    if (pendingQtyInput) {
        let pendingQty = parseInt(pendingQtyInput.value, 10) || 0;
        if (pendingQty > qty) {
            pendingQtyInput.value = qty;
        }
    }

    updateShoeGrandTotal();
}

function changePTPendingQuantity(delta) {
    const qtyInput = document.getElementById('shoe-invoice-pt-qty');
    const pendingQtyInput = document.getElementById('shoe-invoice-pt-pending-qty');
    if (!qtyInput || !pendingQtyInput) return;

    const totalQty = parseInt(qtyInput.value, 10) || 0;
    if (totalQty <= 0) return;

    let pendingQty = parseInt(pendingQtyInput.value, 10) || 0;
    pendingQty = Math.max(0, Math.min(totalQty, pendingQty + delta));
    pendingQtyInput.value = pendingQty;
}

function updateShoeGrandTotal() {
    const regPriceLabel = document.getElementById('shoe-invoice-regular-price');
    const regQtyInput = document.getElementById('shoe-invoice-regular-qty');
    const regTotalLabel = document.getElementById('shoe-invoice-regular-total');

    const ptPriceLabel = document.getElementById('shoe-invoice-pt-price');
    const ptQtyInput = document.getElementById('shoe-invoice-pt-qty');
    const ptTotalLabel = document.getElementById('shoe-invoice-pt-total');

    const grandTotalLabel = document.getElementById('shoe-invoice-total-label');

    let regTotal = 0;
    if (regPriceLabel && regQtyInput) {
        const price = parseFloat(regPriceLabel.getAttribute('data-price') || 0);
        const qty = parseInt(regQtyInput.value, 10) || 0;
        regTotal = price * qty;
        if (regTotalLabel) regTotalLabel.textContent = `₹${regTotal.toFixed(2)}`;
    }

    let ptTotal = 0;
    if (ptPriceLabel && ptQtyInput) {
        const price = parseFloat(ptPriceLabel.getAttribute('data-price') || 0);
        const qty = parseInt(ptQtyInput.value, 10) || 0;
        ptTotal = price * qty;
        if (ptTotalLabel) ptTotalLabel.textContent = `₹${ptTotal.toFixed(2)}`;
    }

    const grandTotal = regTotal + ptTotal;
    if (grandTotalLabel) grandTotalLabel.textContent = `₹${grandTotal.toFixed(2)}`;
}

function generateShoeInvoice(isDraft = false) {
    const studentId = document.getElementById('shoe-invoice-student-id').value;
    
    const regQty = parseInt(document.getElementById('shoe-invoice-regular-qty').value, 10) || 0;
    const regPending = parseInt(document.getElementById('shoe-invoice-regular-pending-qty').value, 10) || 0;
    const regSize = document.getElementById('shoe-invoice-regular-size').value;
    const regPrice = parseFloat(document.getElementById('shoe-invoice-regular-price').getAttribute('data-price') || 0);

    const ptQty = parseInt(document.getElementById('shoe-invoice-pt-qty').value, 10) || 0;
    const ptPending = parseInt(document.getElementById('shoe-invoice-pt-pending-qty').value, 10) || 0;
    const ptSize = document.getElementById('shoe-invoice-pt-size').value;
    const ptPrice = parseFloat(document.getElementById('shoe-invoice-pt-price').getAttribute('data-price') || 0);

    if (regQty === 0 && ptQty === 0) {
        showToast('Please select at least 1 shoe quantity to generate invoice', 'warning');
        return;
    }

    if (isDraft) {
        const totalPending = regPending + ptPending;
        if (totalPending <= 0) {
            showToast('Please set pending quantity to at least 1 to save as draft', 'warning');
            return;
        }
    }

    const items = [];
    if (regQty > 0) {
        items.push({
            item_name: 'Shoes',
            size: regSize,
            quantity: regQty,
            pending_quantity: regPending,
            unit_price: regPrice
        });
    }
    if (ptQty > 0) {
        items.push({
            item_name: 'PT Shoes',
            size: ptSize,
            quantity: ptQty,
            pending_quantity: ptPending,
            unit_price: ptPrice
        });
    }

    const btn = isDraft ? document.getElementById('btn-draft-shoe-invoice') : document.getElementById('btn-submit-shoe-invoice');
    if (btn) btn.disabled = true;

    showLoadingOverlay();

    const payload = {
        school_id: state.activeSchool.id,
        student_id: studentId,
        items: items,
        status: isDraft ? 'Draft' : 'Paid',
        created_by: state.user?.username || state.user?.email || 'Staff'
    };

    fetch(`${API_BASE}/stocks/shoes/invoice`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
    })
    .then(res => res.json())
    .then(data => {
        hideLoadingOverlay();
        if (btn) btn.disabled = false;
        if (data.success) {
            showToast(data.message || 'Shoe invoice generated successfully!');
            closeModal('create-shoe-invoice-modal');
            
            // Reload shoe stocks to reflect decremented quantities (only if not draft)
            loadShoeStocks();
            // Switch to invoices tab and reload invoices
            switchShoesTab('invoices');
        } else {
            showToast(data.message || 'Failed to generate shoe invoice', 'error');
        }
    })
    .catch(err => {
        hideLoadingOverlay();
        if (btn) btn.disabled = false;
        console.error('generateShoeInvoice error', err);
        showToast('Connection error while generating shoe invoice', 'error');
    });
}

// Expose shoe billing functions globally for inline HTML event handling
window.openCreateShoeInvoiceModal = openCreateShoeInvoiceModal;
window.handleRegularShoeSizeChange = handleRegularShoeSizeChange;
window.handlePTShoeSizeChange = handlePTShoeSizeChange;
window.changeRegularQuantity = changeRegularQuantity;
window.changeRegularPendingQuantity = changeRegularPendingQuantity;
window.changePTQuantity = changePTQuantity;
window.changePTPendingQuantity = changePTPendingQuantity;
window.generateShoeInvoice = generateShoeInvoice;

function loadShoeInvoices() {
    if (!state.activeSchool?.id) return;

    fetch(`${API_BASE}/stocks/shoes/invoices?school_id=${encodeURIComponent(state.activeSchool.id)}`)
    .then(res => res.json())
    .then(data => {
        if (data.success && Array.isArray(data.invoices)) {
            state.shoeInvoices = data.invoices || [];
            renderShoeInvoicesTable();
        } else {
            state.shoeInvoices = [];
            renderShoeInvoicesTable();
        }
    })
    .catch(err => {
        console.error('loadShoeInvoices error', err);
        state.shoeInvoices = [];
        renderShoeInvoicesTable();
    });
}

function renderShoeInvoicesTable() {
    const table = document.getElementById('shoe-invoices-table')?.querySelector('tbody');
    const emptyMsg = document.getElementById('empty-shoe-invoices');

    if (!table || !emptyMsg) return;

    table.innerHTML = '';

    if (!state.shoeInvoices || state.shoeInvoices.length === 0) {
        emptyMsg.classList.remove('hidden');
        return;
    }

    emptyMsg.classList.add('hidden');

    state.shoeInvoices.forEach(inv => {
        const tr = document.createElement('tr');
        const formattedDate = new Date(inv.created_at).toLocaleDateString('en-IN', {
            day: 'numeric',
            month: 'short',
            year: 'numeric'
        });
        
        const status = inv.status || 'Paid';
        const isDraft = String(status).toLowerCase() === 'draft';
        const badgeClass = isDraft ? 'badge-warning' : 'badge-success';
        
        let statusBadge = `<span class="badge ${badgeClass}">${status}</span>`;
        if (isDraft) {
            statusBadge = `
                <div style="display: flex; flex-direction: column; align-items: flex-start; gap: 4px;">
                    <span class="badge ${badgeClass}">${status}</span>
                    <button class="btn btn-success btn-xs" style="padding: 2px 6px; font-size: 0.7rem; display: flex; align-items: center; gap: 4px;" onclick="payShoeInvoice('${inv.id}', event)">
                        <i class="ph ph-check-circle"></i> Mark as Paid
                    </button>
                </div>
            `;
        }
        
        tr.innerHTML = `
            <td class="font-medium text-teal">${inv.invoice_number}</td>
            <td class="font-medium">${inv.student_name || '-'}</td>
            <td><span class="badge badge-outline">${inv.std || '-'}</span></td>
            <td class="font-bold">₹${Number(inv.total || 0).toFixed(2)}</td>
            <td>${statusBadge}</td>
            <td>${formattedDate}</td>
            <td class="text-right">
                <button class="btn btn-outline btn-sm" onclick="printShoeInvoice('${inv.id}')" title="Print/View Invoice">
                    <i class="ph ph-printer"></i> Print
                </button>
            </td>
        `;
        table.appendChild(tr);
    });
}

function payShoeInvoice(invoiceId, event) {
    if (event) event.stopPropagation();
    
    if (!confirm('Are you sure you want to mark this shoe invoice as Paid? This will update stock levels.')) {
        return;
    }

    fetch(`${API_BASE}/stocks/shoes/invoices/${invoiceId}/pay`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
    .then(res => res.json())
    .then(data => {
        if (data.success) {
            showToast('Shoe invoice marked as Paid successfully!');
            // Reload shoe stocks to reflect decremented stock
            loadShoeStocks();
            // Reload invoices list
            loadShoeInvoices();
        } else {
            showToast(data.message || 'Failed to update invoice status', 'error');
        }
    })
    .catch(err => {
        console.error('payShoeInvoice error', err);
        showToast('Connection error while updating invoice', 'error');
    });
}

function printShoeInvoice(invoiceId) {
    fetch(`${API_BASE}/stocks/shoes/invoices/${invoiceId}`)
    .then(res => res.json())
    .then(data => {
        if (data.success && data.invoice) {
            const inv = data.invoice;
            const student = data.student || {};
            const items = data.items || [];
            
            // Set paper bill fields
            setPaperBillText('pb-school-name', state.activeSchool?.name || '-');
            setPaperBillText('pb-invoice-id', inv.invoice_number || '-');
            
            const formattedDate = new Date(inv.created_at).toLocaleDateString('en-IN', {
                day: 'numeric',
                month: 'short',
                year: 'numeric'
            });
            const formattedTime = new Date(inv.created_at).toLocaleTimeString('en-IN', {
                hour: '2-digit',
                minute: '2-digit'
            });
            setPaperBillText('pb-date', formattedDate);
            setPaperBillText('pb-time', formattedTime);
            
            const isDraft = String(inv.status).toLowerCase() === 'draft';
            setPaperBillText('pb-payment-mode', isDraft ? 'DRAFT (SHOES)' : 'PAID (SHOES)');
            
            // Handle stamp image (isDraft = true -> no 'paid' class -> red stamp; isDraft = false -> 'paid' class -> green stamp)
            setPaperBillStatusStamp(isDraft ? 'DRAFT' : 'PAID', !isDraft);
            
            // Student details
            setPaperBillText('pb-student-name', student.student_name || student.name || '-');
            setPaperBillText('pb-student-std', student.std || '-');
            setPaperBillText('pb-student-roll', student.sr_no || student.sNo || '-');
            setPaperBillText('pb-phone', student.mobile_no || student.phone || '-');

            // Set items table
            const tbody = document.getElementById('pb-items-body');
            if (tbody) {
                tbody.innerHTML = '';
                items.forEach((it, idx) => {
                    const row = document.createElement('tr');
                    const itemTotal = Number(it.quantity) * Number(it.unit_price);
                    
                    let qtyPending = 0;
                    
                    if (it.size && it.size.includes('(Pending:')) {
                        const match = it.size.match(/\(Pending:\s*(\d+)\)/i);
                        if (match) {
                            qtyPending = parseInt(match[1], 10) || 0;
                        }
                    } else if (isDraft) {
                        qtyPending = it.quantity;
                    }
                    
                    row.innerHTML = `
                        <td style="text-align:center">${idx + 1}</td>
                        <td>${it.item_name}</td>
                        <td style="text-align:center; font-weight: bold;"><span style="color: ${qtyPending > 0 ? '#d32f2f' : '#2e7d32'}; font-weight: bold;">${qtyPending}</span></td>
                        <td style="text-align:center; font-weight: bold;">${it.quantity}</td>
                        <td style="text-align:right">₹${Number(it.unit_price).toFixed(2)}</td>
                        <td style="text-align:right">₹${itemTotal.toFixed(2)}</td>
                    `;
                    tbody.appendChild(row);
                });
            }

            setPaperBillText('pb-subtotal', `₹${Number(inv.total).toFixed(2)}`);
            setPaperBillText('pb-total', `₹${Number(inv.total).toFixed(2)}`);
            setPaperBillText('pb-amount-words', `Rupees ${Math.round(Number(inv.total))} Only`);

            // Open bill print modal
            openModal('bill-draft-modal');
        } else {
            showToast('Failed to fetch invoice details', 'error');
        }
    })
    .catch(err => {
        console.error('printShoeInvoice error', err);
        showToast('Connection error while fetching invoice', 'error');
    });
}

document.addEventListener('DOMContentLoaded', initApp);

