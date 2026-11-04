import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "./lib.js";
import { getDataMode } from "./worstData.js";

const TEXT = {
  ar: {
    brand: "فلوسي",
    brandCode: "FALOUSI QUANT",
    subtitle: "مختبر التحليل المالي وإدارة الثروة الشخصي",
    navDaily: "اليومي والتحليل",
    navWealth: "الثروة والتخطيط",
    navSystem: "الوكيل والنظام",
    nav: {
      chat: "المساعد",
      home: "الرئيسية",
      entries: "العمليات",
      charts: "مختبر البيانات",
      planner: "التخطيط",
      investments: "الاستثمارات",
      people: "الناس",
      inbox: "الوكيل",
      traces: "التتبع",
      settings: "الإعدادات",
      studio: "استوديو الألوان",
      more: "المزيد",
    },
    navDesc: {
      chat: "اتكلم مع المساعد: يجهّز معاك الأبليكيشن ويفتكر اللي بتقوله",
      home: "الرصيد الحر، سرعة الحرق اليومية، التوزيع، وآخر العمليات",
      entries: "سجل العمليات الكامل والفلترة الفورية والتصدير",
      charts: "مختبر تحليلات علم البيانات: التوزيعات، باريتو، الخريطة الحرارية، والتدفقات",
      planner: "الأهداف، تقسيمة الدخل، ومقارنة مسارات الدخل",
      investments: "محفظة ثاندر، ألفا الأصول، التوزيع القطاعي، وسجل التداول",
      people: "الديون المشتركة والفلوس اللي ليك أو عليك",
      inbox: "اقتراحات الوكيل، المراجعات القابلة للتراجع، واستهلاك الذكاء",
      traces: "كل طلب خطوة بخطوة: الصوت، النصوص، استدعاءات النموذج، والكتابة",
      settings: "الحسابات، الميزانية، الفئات، والمظهر",
      studio: "معاينة حية لـ 6 أنظمة ألوان حديثة وتخصيص ألوان الرسوم والواجهة",
    },
    egp: "ج.م",
    freeLeft: "باقي من ميزانية المصاريف الحرة",
    usedOf: (used, budget) => `صرفت ${used} من ${budget}`,
    safePerDay: (amount, days) => `تقدر تصرف ${amount} في اليوم لآخر الشهر (${days} يوم باقي).`,
    safePerDayShort: "المتاح يومياً",
    daysLeft: "أيام متبقية",
    projectedEnd: "المتوقع آخر الشهر",
    budgetStatus: "حالة الإيقاع",
    onPace: "ضمن النطاق الآمن",
    overPace: "أسرع من الإيقاع",
    quickPlaceholder: "اكتب مصروف أو اسأل... مثلاً: 140 قهوة أو صرفت كام مواصلات؟",
    quickHint: "اضغط Enter للإرسال · ⌘K للأوامر",
    send: "ابعت",
    sending: "بيبعت...",
    record: "صوت",
    stopRecord: "ابعت التسجيل",
    recording: "بيسجل...",
    screenshot: "صورة",
    readingImage: "بيقرا الصورة...",
    yes: "أيوه، احفظ",
    no: "لأ، إلغاء",
    pendingTitle: "تأكيد مطلوب",
    addEntry: "عملية بالتفصيل",
    newEntryTrigger: "تفصيل",
    save: "حفظ",
    saving: "بيحفظ...",
    saved: "اتحفظت بنجاح",
    cancel: "إلغاء",
    delete: "مسح",
    loggedOn: "اتسجل",
    fromSms: "رسالة البنك",
    chatUi: {
      introTitle: "أهلاً، أنا المساعد",
      intro: "اتكلم معايا عادي. أقدر أساعدك تجهّز الأبليكيشن خطوة بخطوة: حساباتك، الدخل بييجي إزاي، المصاريف الثابتة، أهدافك، ورقم المصروف الحر. أي تغيير هقترحه في كارت، ومفيش حاجة بتتغير غير لما تدوس «تنفيذ». وبفتكر اللي بتقوله لي.",
      starters: ["ساعدني أجهّز الأبليكيشن من الأول", "عايز أسجل حساباتي وأرصدتها", "إزاي أقسم دخلي؟", "عندي حاجة عايز أحوّش لها"],
      placeholder: "اكتب رسالتك...",
      send: "إرسال",
      thinking: "بيفكر...",
      startOver: "ابدأ من جديد",
      confirmStartOver: "تمسح المحادثة وتبدأ من جديد؟ اللي المساعد فاكره عنك (ملاحظاته) هيفضل.",
      failed: "معرفتش أبعت الرسالة. جرّب تاني.",
      apply: "تنفيذ",
      no: "لأ",
      approved: "اتنفذ",
      rejected: "اترفض",
      types: { account: "حساب جديد", goal: "هدف جديد", budget: "رقم المصروف الحر", split: "تقسيمة الدخل", profile: "الملف الشخصي", email_review: "إيميل ثاندر", allocation: "تقسيم دخل", mode: "طريقة الميزانية" },
      accountTypes: { cash: "كاش", bank: "بنك", wallet: "محفظة", investment: "استثمار" },
      fields: { balance: "الرصيد الحالي", price: "السعر", priority: "الأولوية", free: "المصروف الحر", income: "الدخل", fixed: "الثابت", invest: "الاستثمار", safety: "الاحتياطي" },
    },
    tracesUi: {
      none: "مفيش تتبع لسه.",
      more: "أقدم",
      back: "رجوع",
      open: "التتبع",
      steps: "خطوات",
      input: "المدخل",
      output: "المخرج",
      fields: "التفاصيل",
      outsider: "طلب من بره: محفوظ الوقت والسبب بس.",
      deleteAsk: "مسح التتبع ده نهائياً مع الصوت والصور؟",
      deleted: "اتمسح التتبع",
      email: "الإيميل",
      pick: "اختار خطوة",
      dash: {
        tabs: { list: "القائمة", dashboards: "اللوحات" },
        range: "المدة",
        lastDays: (n) => `آخر ${n} يوم`,
        monthSpend: "صرف الذكاء الشهر ده / السقف",
        rangeSpend: "صرف الذكاء في المدة",
        traceCount: "عدد الطلبات",
        errorRate: "نسبة الأخطاء",
        speed: "السرعة لكل خطوة",
        speedDesc: "الوسيط (p50) وأبطأ 5% (p95) بالمللي ثانية، لكل خطوة ولكل طلب كامل.",
        limit: "حد الـ 5 ثواني",
        limitNote: "الخط المتقطع في صفوف الطلب الكامل هو حد الـ 5 ثواني للتسجيل.",
        cost: "التكلفة باليوم",
        costDesc: "دولار لكل يوم حسب نوع الخطوة.",
        volume: "عدد الطلبات باليوم",
        volumeDesc: "حسب المصدر، ومعاهم محاولات من بره.",
        quality: "الجودة باليوم",
        qualityDesc: "أخطاء، رسائل مش مفهومة، تصحيحات، وعلامات غلط.",
        errors: "أخطاء",
        table: "عرض كجدول",
      },
      readable: "عرض مقروء",
      search: "دوّر في النص…",
      source: "المصدر",
      statusLabel: "الحالة",
      flagLabel: "العلامة",
      anyFlag: "أي علامة",
      from: "من",
      to: "إلى",
      clearFilters: "مسح الفلاتر",
      noMatch: "مفيش تتبع مطابق.",
      flagIt: "علّم كغلط",
      clearFlag: "اتراجع (تمت المراجعة)",
      notePlaceholder: "إيه اللي غلط؟",
      corrections: "اتعدل بعدين",
      edited: "اتعدل",
      removed: "اتمسح",
      runUndone: "اتلغى تشغيل الوكيل",
      byTrace: "التتبع اللي عدّل",
      flags: { bad: "غلط", corrected: "اتصحح", failed: "فشل", unknown: "مش مفهوم", eval: "حالة اختبار" },
      saveCase: "حفظ كحالة اختبار",
      withAudio: "هيتحفظ معاها الفويس.",
      caseText: "النص اللي اتقال أو اتكتب",
      caseIntent: "النية",
      caseKind: "النوع",
      caseAmounts: "المبالغ (بالجنيه، بفاصلة)",
      caseOffset: "فرق التاريخ بالأيام (0 لحد -7)",
      caseHint: "دي الإجابة الصح. سكريبت pull_evals بينزلها في private/evals عشان eval_parser و eval_stt يجربوها.",
      caseSaved: "اتحفظت حالة الاختبار",
      status: { ok: "تمام", error: "خطأ", outsider: "من بره" },
    },
    confirmDelete: "تأكيد المسح",
    edit: "تعديل",
    close: "إغلاق",
    amount: "المبلغ (ج.م)",
    note: "ملاحظة / البيان",
    kind: "النوع",
    category: "الفئة",
    account: "الحساب",
    toAccount: "إلى حساب",
    date: "التاريخ",
    person: "الشخص",
    estimated: "تقديري",
    SharedWith: "مشترك مع غيري",
    addPerson: "إضافة شخص في التقسيمة",
    personName: "اسم الشخص",
    personPart: "نصيبه (ج.م)",
    theyPaid: "هو اللي دفع",
    iPaid: "أنا اللي دفعت",
    myPart: "نصيبي",
    totalAmount: "الإجمالي",
    kinds: {
      free: "مصروف حر",
      fixed: "التزام ثابت",
      goal: "هدف ادخار",
      income: "دخل",
      transfer: "تحويل بين حسابات",
      to_person: "دفعت لحد",
      from_person: "أخدت من حد",
    },
    recentEntries: "آخر العمليات",
    viewAllEntries: "كل العمليات",
    noEntries: "مفيش عمليات في الفترة دي.",
    noMatches: "مفيش عمليات مطابقة للبحث أو الفلتر.",
    allMonths: "كل الشهور",
    allKinds: "كل الأنواع",
    allCategories: "كل الفئات",
    uncategorized: "من غير فئة",
    openCategory: "افتح",
    collapse: "اقفل",
    expand: "افتح",
    allAccounts: "كل الحسابات",
    searchEntries: "ابحث بالملاحظة، الشخص، الفئة، أو الحساب...",
    exportCsv: "تصدير CSV",
    filteredCount: (count) => `${count} عملية`,
    filteredFreeSum: "إجمالي نصيبي الحر",
    clearFilters: "مسح الفلاتر",
    accounts: "الحسابات السائلة",
    totalLiquid: "إجمالي السيولة",
    addAccount: "إضافة حساب",
    accountName: "اسم الحساب",
    openingBalance: "الرصيد الافتتاحي",
    defaultAccount: "افتراضي",
    setDefault: "تعيين افتراضي",
    goals: "الأهداف النشطة",
    addGoal: "هدف جديد",
    goalName: "اسم الهدف",
    incomeUi: {
      modeTitle: "طريقة الميزانية",
      modeDesc: "شهري: رقم حر ثابت كل شهر. حسب الدخل: كل دخل بيتقسم، والرقم الحر هو اللي اتحط فيه من ساعتها ناقص اللي اتصرف.",
      monthly: "شهري",
      income: "حسب الدخل",
      poolSince: (date) => `من ${date}`,
      freeLeft: "باقي من الفلوس الحرة",
      usedOf: (used, total) => `صرفت ${used} من ${total} اتحطوا في الحر`,
      lasts: "يكفّوا قد إيه",
      lastsDays: (days) => `${days} يوم`,
      pace: "متوسط اليوم",
      until: "لحد حوالي",
      noPace: "مفيش مصاريف حرة في آخر 30 يوم، فمش هقدر أحسب المدة.",
      lastsLine: (days, pace) => `بالمعدل ده (${pace} في اليوم) الفلوس الحرة تكفّي حوالي ${days} يوم.`,
      unsplitBanner: (amount, n) => `فيه ${n} دخل لسه متقسمش (${amount}). قسّمه من المخطط.`,
      unsplitTitle: "دخل لسه متقسمش",
      unsplitDesc: "كل دخل بيتقسم على الحر والثابت والاستثمار والأمان والأهداف. الأرقام مبدئياً بنفس نسب آخر تقسيمة.",
      noUnsplit: "كل الدخل متقسم.",
      split: "قسّم",
      splitTitle: "تقسيم دخل",
      proposalWaiting: "فيه اقتراح من المساعد مستنيك",
      unassigned: "مش متقسم",
      overIncome: "أكتر من الدخل بـ",
      recentSplits: "آخر التقسيمات",
      sources: { ai: "المساعد", manual: "إنت" },
      saveSplit: "احفظ التقسيمة",
    },
    plannerUi: {
      price: "السعر",
      priority: "الأولوية",
      readyBy: "جاهز في",
      ready: "جاهز",
      left: "باقي",
      perMonth: "في الشهر",
      invest: "استثمار",
      safety: "احتياطي",
      allocations: "تحويش الأهداف الشهر ده",
      incomeEnds: "الدخل بيقف في",
      monthlyCost: "تكلفة شهرية",
      upfrontCost: "تكلفة مقدمة",
      months: "عدد الشهور",
      notes: "ملاحظات",
      available: "المتاح",
      afterPath: "بعد المسار",
      afterGoals: "بعد الأهداف",
      runway: "يكفي (شهور)",
      normal: "عادي",
      investmentsDown: "لو الاستثمارات نزلت 20%",
      salariesLeft: "مرتبات باقية",
      needed: "المطلوب",
      profileText: "اكتب عن نفسك: الدخل، يوم القبض، أولوياتك. الوكيل بيقرا ده.",
    },
    target: "المستهدف",
    targetDate: "تاريخ الهدف",
    savedSoFar: "متحوش",
    monthlyNeed: "مطلوب شهرياً",
    noGoals: "مفيش أهداف لسه. ضيف أول هدف ادخار علشان تتابع تقدمه.",
    monthlySplit: "تقسيمة الشهر",
    monthlySplitDesc: "وزّع دخل الشهر المتوقع على المصاريف الحرة، الالتزامات الثابتة، والأهداف.",
    expectedIncome: "الدخل المتوقع",
    freeBudget: "المصاريف الحرة",
    fixedBills: "الالتزامات الثابتة",
    goalsPart: "الأهداف والادخار",
    investmentsPart: "الاستثمارات",
    unassigned: "غير متوزع",
    overAssigned: "زيادة عن الدخل",
    balancedSplit: "التقسيمة متوازنة بالظبط",
    savePlan: "حفظ الخطة",
    paths: "مقارنة المسارات",
    pathsDesc: "قارن بين مسارك العادي والافتراض المتحفظ (-20% على العائد الاستثماري).",
    normalPath: "المسار العادي (P50)",
    carefulPath: "مسار التحوط -20% (P10)",
    bullPath: "مسار متفائل +20% (P90)",
    principalOnly: "أصل الإيداعات فقط (0%)",
    compoundingFanTitle: "مروحة التراكم لـ 36 شهراً (P10 / P50 / P90 مقابل أصل المبلغ)",
    addPath: "مسار جديد",
    pathName: "اسم المسار",
    monthlyContribution: "إيداع شهري (ج.م)",
    expectedReturn: "العائد السنوي %",
    afterOneYear: "بعد سنة",
    afterThreeYears: "بعد 3 سنين",
    noPaths: "مفيش مسارات مقارنة لسه. ضيف مسار علشان تشوف الفرق بعد سنة و3 سنين.",
    netWorth: "صافي الثروة",
    cashAndBank: "كاش وبنوك",
    withPeople: "عند الناس",
    onTrack: "منحنى الحرق التراكمي، نطاق الربيعيات (IQR P25-P75)، والنبض اليومي",
    actualCumulative: "الحرق التراكمي",
    budgetPaceLine: "المسار الخطي للميزانية",
    dailyImpulse: "إنفاق اليوم",
    iqrBand: "نطاق P25-P75 المعتاد",
    monthHistory: "تحلل التدفقات الشهرية ومعدل الادخار والاستثمار (%)",
    savingsRatePct: "معدل الادخار والاستثمار %",
    netWorthHistory: "تطور هيكل صافي الثروة (مكدس: استثمارات + كاش + ديون)",
    topCategories: "تحليل باريتو للفئات (منحنى 80/20 واستهلاك السقف)",
    cumSharePct: "الحصة التراكمية %",
    topNotes: "مصفوفة التكرار مقابل متوسط التذكرة (Frequency vs. Mean Ticket)",
    txFrequency: "عدد المرات",
    meanTicket: "متوسط العملية",
    tableToggle: "عرض البيانات الخام كجدول",
    quantMetrics: {
      savingsRate: "معدل الادخار والاستثمار",
      burnVelocity: "سرعة الحرق اليومي",
      dailySigma: "الانحراف المعياري اليومي (σ)",
      cv: "معامل الاختلاف (CV)",
      liquidRunway: "مدرج السيولة (شهور)",
      medianTx: "وسيط العملية (P50)",
      meanTx: "متوسط العملية (μ)",
      p90Tx: "المئين 90 (P90)",
      skew: "معامل الالتواء (Skew)",
    },
    dowTitle: "توزيع الإنفاق حسب أيام الأسبوع (المتوسط μ مقابل الوسيط P50)",
    heatmapTitle: "خريطة الكثافة الحرارية للإنفاق اليومي (الأسبوع × يوم الأسبوع)",
    histTitle: "مدرج توزيع أحجام العمليات (Histogram) ومؤشرات التشتت والربيعيات",
    radarTitle: "رادار توازن المحفظة والميزانية (6 أبعاد كمية)",
    peopleSummaryOwed: "فلوس ليا عند الناس",
    peopleSummaryOwing: "فلوس عليا للناس",
    owesMe: "ليا عنده",
    iOwe: "عليّا ليه",
    settled: "خالص",
    forgive: "سامحته (يتحسب مصروف حر)",
    keepIt: "خلاص مش هيرجع (يتقفل الرصيد)",
    forgiveHint: "هيقفل الرصيد ويحسب المبلغ ضمن مصاريفك الحرة الشهر ده.",
    keepHint: "هيقفل الرصيد من غير ما يأثر على ميزانية مصاريفك.",
    noPeople: "مفيش حسابات مفتوحة مع حد دلوقتي.",
    portfolioValue: "قيمة المحفظة الحالية",
    holdings: "الأصول والمراكز",
    holdingsAlphaChart: "مقارنة تكلفة الشراء مقابل القيمة السوقية والعائد (%) لكل أصل",
    assetAllocationChart: "التوزيع النسبي لفئات الأصول (الوزن %)",
    trades: "سجل التداولات",
    addTrade: "إضافة عملية تداول",
    recordValue: "تسجيل القيمة الحالية",
    uploadThndrShot: "لقطة شاشة من ثاندر",
    ticker: "الرمز (مثلاً COMI أو جرام عيار 24)",
    assetClass: "نوع الأصل",
    assetClasses: {
      all: "الكل",
      stock: "أسهم",
      fund: "صناديق",
      gold: "دهب",
    },
    side: "العملية",
    sides: { buy: "شراء", sell: "بيع", dividend: "توزيع أرباح" },
    quantity: "الكمية",
    pricePerUnit: "سعر الوحدة (ج.م)",
    fees: "العمولة والرسوم (ج.م)",
    costBasis: "تكلفة الشراء",
    currentValue: "القيمة الحالية",
    unrealizedGain: "ربح غير محقق",
    realizedGain: "ربح محقق",
    totalRealized: "إجمالي الأرباح المحققة",
    totalUnrealized: "إجمالي غير المحقق",
    unvalued: "بدون تقييم حالي",
    noHoldings: "مفيش مراكز مفتوحة في الفئة دي.",
    noTrades: "مفيش عمليات تداول مسجلة لسه.",
    categoryLimits: "سقف الفئات الشهري",
    categoryLimitsDesc: "حد أقصى اختياري لكل فئة علشان يظهرلك تنبيه مبكر لما تقرب منه.",
    monthlyLimit: "السقف الشهري",
    noLimit: "بدون سقف",
    language: "اللغة والاتجاه",
    languageDesc: "تغيير لغة الواجهة واتجاه الصفحة فوراً بين العربية والإنجليزية.",
    themeLabel: "المظهر والإضاءة",
    themeDesc: "اختر بين الوضع الفاتح أو الداكن أو تلقائي حسب الجهاز.",
    themeLight: "نهاري فاتح",
    themeDark: "ليلي داكن",
    themeSystem: "تلقائي",
    budgetDesc: "الميزانية الشهرية للمصاريف الحرة اللي بيتحسب عليها المتاح يومياً.",
    accountsDesc: "الحسابات البنكية، المحافظ، والكاش اللي بتخرج منها أو تدخلها الفلوس.",
    arabic: "العربية",
    english: "English",
    insight: "ملاحظة الوكيل الذكي",
    proposals: "اقتراحات مستنية موافقتك",
    proposalsDesc: "الوكيل مبيعدلش أي سقف أو رصيد أو عملية من غير موافقتك الصريحة هنا.",
    approve: "موافقة وتنفيذ",
    reject: "رفض",
    noProposals: "مفيش اقتراحات مفتوحة دلوقتي.",
    agentRuns: "سجل خطوات الوكيل",
    agentRunsDesc: "كل خطوة الوكيل عملها مسجلة هنا وتقدر ترجع فيها بضغطة واحدة.",
    undo: "تراجع",
    undone: "تم التراجع",
    noRuns: "مفيش خطوات مسجلة للوكيل لسه.",
    profile: "الملف الشخصي للوكيل",
    profileDesc: "معلومات أساسية بياخدها الوكيل في الاعتبار لما يحلل مصاريفك وأهدافك.",
    incomeNote: "ملاحظة عن الدخل ومواعيد القبض",
    payday: "يوم القبض في الشهر",
    riskNote: "تفضيل المخاطرة في الاستثمار",
    focusNote: "التركيز المالي الحالي",
    agentNotes: "ذاكرة الوكيل وملاحظاته",
    noNotes: "مفيش ملاحظات محفوظة في ذاكرة الوكيل.",
    aiUsage: "استهلاك الذكاء الاصطناعي هذا الشهر",
    commandPlaceholder: "ابحث عن صفحة، أو اكتب أمراً سريعاً...",
    commandNav: "التنقل السريع",
    commandActions: "إجراءات سريعة",
    commandOpenEntry: "إضافة عملية مفصلة جديدة",
    commandToggleTheme: "تبديل المظهر (فاتح / داكن)",
    commandToggleLang: "تبديل اللغة (عربي / English)",
    commandExportCsv: "تصدير العمليات كملف CSV",
    dataModeLabel: "البيانات",
    dataLive: "حي",
    dataWorst: "ضغط",
    dataEmpty: "فارغ",
    studioTitle: "استوديو الألوان والثيمات التفاعلي",
    studioSub: "جرّب وقارن بين 6 أنظمة لونية حديثة (في الوضعين الفاتح والداكن) أو خصّص ألوان السلاسل البيانية بنفسك.",
    applyPalette: "تفعيل هذا الثيم",
    activePalette: "مفعّل حالياً",
    customColorsTitle: "تخصيص دقيق لألوان الرسوم والواجهة (Live Token Mixer)",
    resetCustom: "إعادة لضبط الثيم الأصلي",
  },
  en: {
    brand: "Falousi",
    brandCode: "FALOUSI QUANT",
    subtitle: "Personal Finance & Quantitative Wealth Lab",
    navDaily: "Daily & Quant",
    navWealth: "Wealth & Planning",
    navSystem: "Agent & System",
    nav: {
      chat: "Assistant",
      home: "Home",
      entries: "Entries",
      charts: "Quant Lab",
      planner: "Planner",
      investments: "Investments",
      people: "People",
      inbox: "Agent",
      traces: "Traces",
      settings: "Settings",
      studio: "Theme Studio",
      more: "More",
    },
    navDesc: {
      chat: "Talk to the assistant: it sets the app up with you and remembers what you say",
      home: "Free-to-spend position, daily burn velocity, distribution, and recent ledger",
      entries: "Full transaction ledger, instant filters, and CSV export",
      charts: "Data-science analytics: Pareto 80/20, IQR burn cone, calendar heatmap, and distributions",
      planner: "Savings goals, monthly income split, and income paths",
      investments: "Thndr holdings, alpha decomposition, asset allocation, and trade log",
      people: "Shared expense balances and one-click settlements",
      inbox: "Agent proposals, reversible runs, and AI spend meter",
      traces: "Every request step by step: audio, prompts, model calls and writes",
      settings: "Accounts, free budget, category caps, and appearance",
      studio: "Interactive 6-palette comparison lab and live CSS token mixer",
    },
    egp: "EGP",
    freeLeft: "Free-to-spend remaining this month",
    usedOf: (used, budget) => `${used} spent of ${budget}`,
    safePerDay: (amount, days) => `Safe to spend ${amount}/day for the rest of the month (${days}d left).`,
    safePerDayShort: "Safe / day",
    daysLeft: "Days left",
    projectedEnd: "Projected month-end",
    budgetStatus: "Pace status",
    onPace: "Within pace",
    overPace: "Burning hot",
    quickPlaceholder: "Log an expense or ask... e.g. 140 coffee or how much on uber?",
    quickHint: "Press Enter to send · ⌘K for commands",
    send: "Send",
    sending: "Sending...",
    record: "Voice",
    stopRecord: "Send voice",
    recording: "Recording...",
    screenshot: "Receipt",
    readingImage: "Reading...",
    yes: "Yes, save",
    no: "No, cancel",
    pendingTitle: "Confirmation needed",
    addEntry: "Detailed entry",
    newEntryTrigger: "Detailed",
    save: "Save",
    saving: "Saving...",
    saved: "Saved",
    cancel: "Cancel",
    delete: "Delete",
    loggedOn: "logged",
    fromSms: "Bank SMS",
    chatUi: {
      introTitle: "Hi, I'm the assistant",
      intro: "Talk to me normally. I can help you set the app up step by step: your accounts, how income arrives, fixed costs, goals and the free-to-spend number. Any change comes as a card, and nothing changes until you tap Apply. I remember what you tell me.",
      starters: ["Help me set the app up from scratch", "I want to add my accounts and balances", "How should I split my income?", "There's something I want to save for"],
      placeholder: "Write a message...",
      send: "Send",
      thinking: "Thinking...",
      startOver: "Start over",
      confirmStartOver: "Clear the conversation and start over? What the assistant remembers about you (its notes) stays.",
      failed: "Couldn't send the message. Try again.",
      apply: "Apply",
      no: "No",
      approved: "Applied",
      rejected: "Rejected",
      types: { account: "New account", goal: "New goal", budget: "Free-to-spend number", split: "Income split", profile: "Profile", email_review: "Thndr email", allocation: "Split of an income", mode: "Budget mode" },
      accountTypes: { cash: "Cash", bank: "Bank", wallet: "Wallet", investment: "Investment" },
      fields: { balance: "Current balance", price: "Price", priority: "Priority", free: "Free to spend", income: "Income", fixed: "Fixed", invest: "Invest", safety: "Safety" },
    },
    tracesUi: {
      none: "No traces yet.",
      more: "Older",
      back: "Back",
      open: "Trace",
      steps: "steps",
      input: "Input",
      output: "Output",
      fields: "Details",
      outsider: "Outsider request: only the time and reason are kept.",
      deleteAsk: "Delete this trace for good, with its audio and images?",
      deleted: "Trace deleted",
      email: "Email",
      pick: "Pick a step",
      dash: {
        tabs: { list: "List", dashboards: "Dashboards" },
        range: "Range",
        lastDays: (n) => `Last ${n} days`,
        monthSpend: "AI spend this month / cap",
        rangeSpend: "AI spend in range",
        traceCount: "Requests",
        errorRate: "Error rate",
        speed: "Speed per step",
        speedDesc: "Median (p50) and slowest 5% (p95) in milliseconds, per step and per whole request.",
        limit: "5-second limit",
        limitNote: "The dashed line on whole-request rows is the 5-second logging limit.",
        cost: "Cost per day",
        costDesc: "USD per day by step type.",
        volume: "Requests per day",
        volumeDesc: "By source, plus outsider attempts.",
        quality: "Quality per day",
        qualityDesc: "Errors, messages not understood, corrections, and wrong flags.",
        errors: "Errors",
        table: "Show as table",
      },
      readable: "Readable",
      search: "Search text…",
      source: "Source",
      statusLabel: "Status",
      flagLabel: "Flag",
      anyFlag: "Any flag",
      from: "From",
      to: "To",
      clearFilters: "Clear filters",
      noMatch: "No matching traces.",
      flagIt: "Flag as wrong",
      clearFlag: "Clear (reviewed)",
      notePlaceholder: "What went wrong?",
      corrections: "Changed later",
      edited: "Edited",
      removed: "Deleted",
      runUndone: "Agent run undone",
      byTrace: "Trace that changed it",
      flags: { bad: "Wrong", corrected: "Corrected", failed: "Failed", unknown: "Not understood", eval: "Eval case" },
      saveCase: "Save as eval case",
      withAudio: "The voice note is saved with it.",
      caseText: "What was said or typed",
      caseIntent: "Intent",
      caseKind: "Kind",
      caseAmounts: "Amounts (EGP, comma separated)",
      caseOffset: "Date offset in days (0 to -7)",
      caseHint: "This is the right answer. scripts/pull_evals.py downloads it into private/evals for eval_parser and eval_stt.",
      caseSaved: "Eval case saved",
      status: { ok: "OK", error: "Error", outsider: "Outsider" },
    },
    confirmDelete: "Confirm delete",
    edit: "Edit",
    close: "Close",
    amount: "Amount (EGP)",
    note: "Note / Description",
    kind: "Kind",
    category: "Category",
    account: "Account",
    toAccount: "To account",
    date: "Date",
    person: "Person",
    estimated: "Estimated",
    SharedWith: "Split with others",
    addPerson: "Add person to split",
    personName: "Person name",
    personPart: "Their share (EGP)",
    theyPaid: "They paid",
    iPaid: "I paid",
    myPart: "My share",
    totalAmount: "Total",
    kinds: {
      free: "Free spend",
      fixed: "Fixed bill",
      goal: "Goal saving",
      income: "Income",
      transfer: "Transfer",
      to_person: "Paid to person",
      from_person: "Received from person",
    },
    recentEntries: "Recent entries",
    viewAllEntries: "View all",
    noEntries: "No entries recorded for this period.",
    noMatches: "No entries match your active search or filters.",
    allMonths: "All months",
    allKinds: "All kinds",
    allCategories: "All categories",
    uncategorized: "Uncategorized",
    openCategory: "Open",
    collapse: "Collapse",
    expand: "Expand",
    allAccounts: "All accounts",
    searchEntries: "Search note, person, category, or account...",
    exportCsv: "Export CSV",
    filteredCount: (count) => `${count} entries`,
    filteredFreeSum: "Filtered free share",
    clearFilters: "Reset filters",
    accounts: "Liquid accounts",
    totalLiquid: "Total liquid",
    addAccount: "Add account",
    accountName: "Account name",
    openingBalance: "Opening balance",
    defaultAccount: "Default",
    setDefault: "Set default",
    goals: "Active goals",
    addGoal: "New goal",
    goalName: "Goal name",
    incomeUi: {
      modeTitle: "Budget mode",
      modeDesc: "Monthly: one free number each calendar month. By income: each income is split, and free to spend is what went into free since then minus what was spent.",
      monthly: "Monthly",
      income: "By income",
      poolSince: (date) => `Since ${date}`,
      freeLeft: "Free money left",
      usedOf: (used, total) => `${used} spent of ${total} put into free`,
      lasts: "Lasts",
      lastsDays: (days) => `${days} days`,
      pace: "Daily average",
      until: "Until about",
      noPace: "No free spending in the last 30 days, so there is no pace to measure.",
      lastsLine: (days, pace) => `At this pace (${pace} a day), the free money lasts about ${days} days.`,
      unsplitBanner: (amount, n) => `${n} income not split yet (${amount}). Split it in the Planner.`,
      unsplitTitle: "Income not split yet",
      unsplitDesc: "Each income is split across free, fixed, invest, safety and goals. The amounts start at your last split's proportions.",
      noUnsplit: "All income is split.",
      split: "Split",
      splitTitle: "Split an income",
      proposalWaiting: "The assistant proposed a split",
      unassigned: "Unassigned",
      overIncome: "Over the income by",
      recentSplits: "Recent splits",
      sources: { ai: "Assistant", manual: "You" },
      saveSplit: "Save split",
    },
    plannerUi: {
      price: "Price",
      priority: "Priority",
      readyBy: "Ready by",
      ready: "Ready",
      left: "Left",
      perMonth: "per month",
      invest: "Invest",
      safety: "Safety",
      allocations: "Goal set-asides this month",
      incomeEnds: "Income ends",
      monthlyCost: "Monthly cost",
      upfrontCost: "Upfront cost",
      months: "Months",
      notes: "Notes",
      available: "Available",
      afterPath: "After path",
      afterGoals: "After goals",
      runway: "Runway (months)",
      normal: "Normal",
      investmentsDown: "If investments fall 20%",
      salariesLeft: "Salaries left",
      needed: "Needed",
      profileText: "Write about yourself: income, payday, priorities. The agent reads this.",
    },
    target: "Target",
    targetDate: "Target date",
    savedSoFar: "Saved",
    monthlyNeed: "Monthly need",
    noGoals: "No active goals yet. Add a target to track your monthly savings progress.",
    monthlySplit: "Monthly income split",
    monthlySplitDesc: "Allocate expected monthly income across free spending, fixed bills, goals, and investments.",
    expectedIncome: "Expected income",
    freeBudget: "Free spending",
    fixedBills: "Fixed bills",
    goalsPart: "Goals & savings",
    investmentsPart: "Investments",
    unassigned: "Unassigned",
    overAssigned: "Over-allocated",
    balancedSplit: "Fully allocated",
    savePlan: "Save plan",
    paths: "Path scenarios",
    pathsDesc: "Compare your normal compounding assumption against a conservative -20% return stress test.",
    normalPath: "Normal Base (P50)",
    carefulPath: "Stress -20% (P10)",
    bullPath: "Bull +20% (P90)",
    principalOnly: "Principal Only (0%)",
    compoundingFanTitle: "36-Month Compounding Fan (P10 / P50 / P90 vs. Principal)",
    addPath: "New path",
    pathName: "Path name",
    monthlyContribution: "Monthly contribution (EGP)",
    expectedReturn: "Annual return %",
    afterOneYear: "After 1 year",
    afterThreeYears: "After 3 years",
    noPaths: "No comparison paths yet. Add a path to project 1-year and 3-year outcomes.",
    netWorth: "Net worth",
    cashAndBank: "Cash & bank",
    withPeople: "With people",
    onTrack: "Cumulative Burn Trajectory, Historical IQR Cone (P25-P75) & Daily Impulse",
    actualCumulative: "Actual cumulative",
    budgetPaceLine: "Linear target pace",
    dailyImpulse: "Daily impulse",
    iqrBand: "Normal P25-P75 band",
    monthHistory: "Monthly Cash-Flow Decomposition & Savings Rate (%)",
    savingsRatePct: "Savings + Inv Rate %",
    netWorthHistory: "Net Worth Stacked Composition Trajectory (Investments + Cash + People)",
    topCategories: "Category Pareto (80/20 Lorenz Curve) & Cap Utilization",
    cumSharePct: "Cumulative Share %",
    topNotes: "Merchant / Note Frequency vs. Mean Ticket Quadrant",
    txFrequency: "Frequency (tx)",
    meanTicket: "Mean ticket",
    tableToggle: "Inspect raw data table",
    quantMetrics: {
      savingsRate: "Savings & Inv Rate",
      burnVelocity: "Burn Velocity / day",
      dailySigma: "Daily Spend Std Dev (σ)",
      cv: "Coeff. of Variation (CV)",
      liquidRunway: "Liquid Runway (mo)",
      medianTx: "Median Ticket (P50)",
      meanTx: "Mean Ticket (μ)",
      p90Tx: "90th Percentile (P90)",
      skew: "Skewness",
    },
    dowTitle: "Day-of-Week Spend Profile (Mean μ vs. Median P50)",
    heatmapTitle: "Daily Spend Intensity Matrix (Week of Month × Day of Week)",
    histTitle: "Transaction Size Distribution (Histogram) & Quantile Box Summary",
    radarTitle: "6-Axis Financial Health & Allocation Radar",
    peopleSummaryOwed: "Owed to me",
    peopleSummaryOwing: "I owe others",
    owesMe: "Owes me",
    iOwe: "I owe",
    settled: "Settled",
    forgive: "Forgive (counts as my free spend)",
    keepIt: "Keep it (closes balance at zero cost)",
    forgiveHint: "Closes the balance and records the amount under your free spending this month.",
    keepHint: "Closes the balance without affecting your free spending budget.",
    noPeople: "No open shared balances right now.",
    portfolioValue: "Current portfolio value",
    holdings: "Holdings & positions",
    holdingsAlphaChart: "Cost Basis vs. Market Value & Return (%) by Holding",
    assetAllocationChart: "Asset Class Weight Decomposition (%)",
    trades: "Trade history",
    addTrade: "Log trade",
    recordValue: "Update valuation",
    uploadThndrShot: "Upload Thndr screenshot",
    ticker: "Ticker / Asset (e.g. COMI, Gold 24K)",
    assetClass: "Asset class",
    assetClasses: {
      all: "All",
      stock: "Stocks",
      fund: "Funds",
      gold: "Gold",
    },
    side: "Side",
    sides: { buy: "Buy", sell: "Sell", dividend: "Dividend" },
    quantity: "Quantity",
    pricePerUnit: "Unit price (EGP)",
    fees: "Fees (EGP)",
    costBasis: "Cost basis",
    currentValue: "Current value",
    unrealizedGain: "Unrealized P&L",
    realizedGain: "Realized P&L",
    totalRealized: "Total realized",
    totalUnrealized: "Total unrealized",
    unvalued: "Awaiting valuation",
    noHoldings: "No positions in this asset class.",
    noTrades: "No trades logged yet.",
    categoryLimits: "Category monthly caps",
    categoryLimitsDesc: "Optional monthly limit per category so you see early pace warnings.",
    monthlyLimit: "Monthly cap",
    noLimit: "No cap",
    language: "Language & direction",
    languageDesc: "Switch interface language and RTL/LTR layout direction immediately.",
    themeLabel: "Appearance & theme",
    themeDesc: "Choose between light paper, dark mode, or system preference.",
    themeLight: "Light",
    themeDark: "Dark",
    themeSystem: "System",
    budgetDesc: "Monthly free-spending budget used to compute your daily safe-to-spend pace.",
    accountsDesc: "Bank accounts, mobile wallets, and cash balances tracked across entries.",
    arabic: "العربية",
    english: "English",
    insight: "Agent insight",
    proposals: "Open proposals awaiting approval",
    proposalsDesc: "The agent never mutates budgets, categories, or entries without your approval here.",
    approve: "Approve & apply",
    reject: "Reject",
    noProposals: "No open proposals waiting for review.",
    agentRuns: "Agent activity log",
    agentRunsDesc: "Every automated action is logged here and can be reversed with one click.",
    undo: "Undo",
    undone: "Undone",
    noRuns: "No agent activity runs recorded yet.",
    profile: "Owner profile for agent",
    profileDesc: "Context the assistant uses when evaluating your pace, goals, and portfolio.",
    incomeNote: "Income & cadence note",
    payday: "Payday of month",
    riskNote: "Investment risk comfort",
    focusNote: "Current financial priority",
    agentNotes: "Agent memory notes",
    noNotes: "No memory notes stored by the agent yet.",
    aiUsage: "Monthly AI budget usage",
    commandPlaceholder: "Jump to a view, switch palette, or run an action...",
    commandNav: "Navigate",
    commandActions: "Actions",
    commandOpenEntry: "Open detailed entry sheet",
    commandToggleTheme: "Toggle light / dark theme",
    commandToggleLang: "Switch Arabic / English",
    commandExportCsv: "Export current entries as CSV",
    dataModeLabel: "Data",
    dataLive: "Live",
    dataWorst: "Worst",
    dataEmpty: "Empty",
    studioTitle: "Interactive Theme & Palette Studio",
    studioSub: "Preview and switch between 6 modern design & data-science palettes in Light or Dark mode, or mix your own tokens live.",
    applyPalette: "Apply Palette",
    activePalette: "Active Palette",
    customColorsTitle: "Live Token & Series Color Mixer",
    resetCustom: "Reset to preset defaults",
  },
};

const SEED_AR_TO_EN = {
  "كاش": "Cash",
  "بنك": "Bank",
  "بنك CIB": "CIB Bank",
  "إنستا باي / محفظة": "InstaPay / Wallet",
  "إنستا باي": "InstaPay",
  "فودافون كاش": "Vodafone Cash",
  "ثاندر": "Thndr",
  "محفظة": "Wallet",
  "أكل وشرب": "Food & Dining",
  "أكل وشرب ومناسبات عائلية": "Food, Dining & Family Events",
  "أكل": "Food",
  "قهوة": "Coffee",
  "قهوة الصبح": "Morning Coffee",
  "شاي": "Tea",
  "مواصلات": "Transport",
  "بنزين": "Fuel / Gas",
  "تسوق": "Shopping",
  "سوق": "Groceries",
  "بقالة": "Groceries",
  "بيت وفواتير": "Home & Bills",
  "بيت": "Home",
  "فواتير": "Bills",
  "إيجار": "Rent",
  "إيجار الشقة": "Apartment Rent",
  "إيجار الجراج": "Garage Rent",
  "صحة": "Health & Medical",
  "صيدلية": "Pharmacy",
  "صيدلية وصحة": "Pharmacy & Health",
  "جيم": "Gym",
  "اشتراك الجيم": "Gym Membership",
  "اشتراك": "Subscription",
  "ترفيه": "Entertainment",
  "هدية": "Gift",
  "مرتب": "Salary",
  "قبض": "Salary",
  "مرتب شهر نوفمبر": "November Salary",
  "سلفة": "Loan",
  "رجعلي": "Repaid to me",
  "مش متسجل": "Unlogged",
  "زيادة": "Surplus",
  "من صورة": "From screenshot",
  "الإجمالي": "Total",
  "شحن موبايل": "Mobile Top-up",
  "شحن عداد": "Meter Top-up",
  "أوبر": "Uber",
  "أوبر ومواصلات": "Uber & Transport",
  "غداء وعشاء خارجي": "Dining Out (Lunch & Dinner)",
  "تسوق ومستلزمات": "Shopping & Essentials",
  "فواتير وشحن": "Bills & Top-ups",
  "غداء مع الفريق": "Team Lunch",
  "سوبرماركت سعودي": "Seoudi Supermarket",
  "قهوة ومخبوزات": "Coffee & Bakery",
  "أوبر للمكتب": "Uber to Office",
  "تحويل لبنك CIB": "Transfer to CIB Bank",
  "سلفة سريعة": "Quick Loan",
  "فاتورة الإنترنت والكهرباء": "Internet & Electricity Bill",
  "أدوية وفيتامينات": "Medicine & Vitamins",
  "عشاء مشترك": "Shared Dinner",
  "عشاء مشترك في المعادي": "Shared Dinner in Maadi",
  "سبانيش لاتيه وكرواسون": "Spanish Latte & Croissant",
  "أوبر للتجمع الخامس": "Uber to New Cairo (5th Settlement)",
  "مستلزمات مكتب وإلكترونيات": "Office Supplies & Electronics",
  "قهوة مختصة V60": "V60 Specialty Coffee",
  "برنش الجمعة في الزمالك": "Friday Brunch in Zamalek",
  "صيدلية وفيتامينات شهرية": "Pharmacy & Monthly Vitamins",
  "أوبر وسط البلد": "Uber to Downtown",
  "طلبات سوبرماركت للبيت": "Home Supermarket Groceries",
  "فلات وايت الصبح": "Morning Flat White",
  "تموين بنزين 95": "95 Octane Fuel Fill-up",
  "كتب ومراجع علم بيانات": "Data Science Books & References",
  "إيجار وصيانة الشهر": "Monthly Rent & Maintenance",
  "غداء الجمعة مع العائلة": "Friday Family Lunch",
  "تحويل لصندوق الطوارئ": "Transfer to Emergency Fund",
  "إسبريسو دبل": "Double Espresso",
  "شحن عداد كهرباء وإنترنت فايبر": "Electricity Meter & Fiber Internet",
  "ملابس خريفية": "Autumn Apparel",
  "فطور وقهوة أول الشهر": "Month-Start Breakfast & Coffee",
  "راتب ومكافأة الربع": "Monthly Salary & Quarterly Bonus",
  "قسط صندوق الطوارئ": "Emergency Fund Contribution",
  "فول وفطار": "Foul & Breakfast",
  "بنزين 92": "92 Octane Fuel",
  "قهوة مختصة": "Specialty Coffee",
  "كتب ومراجع": "Books & References",
  "خضار وفاكهة": "Vegetables & Fruit",
  "أوبر مشوار مسائي": "Evening Uber Ride",
  "صندوق الطوارئ (6 شهور)": "Emergency Fund (6 Months)",
  "سفرية الصيف - دهب وأوروبا": "Summer Trip - Dahab & Europe",
  "سفرية دهب": "Dahab Trip",
  "تحديث اللابتوب": "Laptop Upgrade",
  "محفظة الأسهم (ثاندر)": "Equity Portfolio (Thndr)",
  "محفظة الأسهم وصناديق الدخل (ثاندر)": "Equities & Income Funds Portfolio (Thndr)",
  "سبيكة ذهب عيار 24 + صندوق نقدي": "24K Gold Bullion + Money Market Fund",
  "سبائك وصناديق ذهب": "Gold Bullion & Funds",
  "صندوق دخل ثابت": "Fixed Income Fund",
  "أحمد": "Ahmed",
  "أحمد طارق": "Ahmed Tarek",
  "أحمد طارق عبد الرحمن": "Ahmed Tarek Abdelrahman",
  "سارة": "Sara",
  "سارة محمود": "Sara Mahmoud",
  "سارة محمود الشافعي": "Sara Mahmoud El-Shafei",
  "كريم": "Karim",
  "كريم حسن": "Karim Hassan",
  "كريم حسن المنشاوي": "Karim Hassan El-Menshawy",
  "محمد": "Mohamed",
  "ماما": "Mom",
  "صاحبي": "My Friend",
  "مصروف سريع": "Quick expense",
  "سرعة الحرق اليومي (413.8 ج.م/يوم) أقل بـ 31% من السقف اليومي المتاح؛ معامل الاختلاف اليومي مستقر عند CV = 0.64 مع تركز 38% من الإنفاق يومي الخميس والجمعة.":
    "Daily burn velocity (413.8 EGP/day) is 31% below your safe daily cap; daily coefficient of variation is stable at CV = 0.64 with 38% of spend concentrated on Thu & Fri.",
  "سمعت 12,450.75 ج.م عزومة عشاء كبيرة ومشتريات للبيت مع أحمد طارق وسارة محمود وكريم حسن، صح؟":
    "Heard 12,450.75 EGP for a large dinner gathering and home groceries split with Ahmed Tarek, Sara Mahmoud, and Karim Hassan — confirm?",
  "تنبيه: تجاوزت ميزانية المصاريف الحرة بمقدار 4,450.50 ج.م قبل نهاية الشهر بـ 4 أيام بسبب بند التسوق والعزومات المشتركة.":
    "Alert: Free spending budget exceeded by 4,450.50 EGP with 4 days left in the month, driven by shopping and shared dining.",
  "عزومة عشاء كبيرة جداً في الزمالك مع صحاب الشغل والأسرة شاملة الخدمة والضريبة والحلويات":
    "Large dinner gathering in Zamalek with work colleagues and family including service, tax, and desserts",
  "صرف القهوة زاد 18% آخر شهرين؛ نقترح رفع السقف من 1,800 إلى 2,000 ج.م أو تفعيل تنبيه عند 1,500 ج.م.":
    "Coffee spending rose 18% over the last two months; we suggest raising the monthly cap from 1,800 to 2,000 EGP or setting an alert at 1,500 EGP.",
  "مراجعة مصاريف أمس وتحديث ملاحظة الإيقاع اليومي على الصفحة الرئيسية.":
    "Reviewed yesterday's expenses and updated the daily burn-pace insight on the Home screen.",
  "قراءة فاتورة شراء 100 سهم COMI من بريد ثاندر وتسجيلها في المحفظة.":
    "Parsed Thndr email receipt for buying 100 COMI shares and logged the trade in your portfolio.",
  "الراتب بينزل يوم 27 من كل شهر في حساب CIB.":
    "Salary is deposited on the 27th of each month into CIB Bank.",
  "يفضل إبقاء مصاريف القهوة تحت 1,800 ج.م شهرياً.":
    "Prefer keeping coffee spending below 1,800 EGP per month.",
  "راتب شهري ثابت + مكافأة ربع سنوية": "Fixed monthly salary + quarterly bonus",
  "متوازن يميل للنمو (أسهم قيادية + دهب + صناديق نقدية)":
    "Balanced growth-tilted (blue-chip equities + gold + money market funds)",
  "إقفال صندوق الطوارئ قبل مايو 2027": "Complete 6-month emergency fund before May 2027",
};

const SEED_EN_TO_AR = Object.fromEntries(
  Object.entries(SEED_AR_TO_EN).map(([ar, en]) => [en.toLowerCase(), ar])
);

const ARABIC_CHAR_RE = /[\u0600-\u06FF]/;
const LATIN_WORD_RE = /[A-Za-z]{2,}/;

function loadLocalCache(targetLang) {
  if (typeof localStorage === "undefined") return {};
  try {
    return JSON.parse(localStorage.getItem(`falousi.tr.${targetLang}`) || "{}");
  } catch {
    return {};
  }
}

function saveLocalCache(targetLang, map) {
  if (typeof localStorage === "undefined") return;
  try {
    const keys = Object.keys(map);
    const trimmed = keys.length > 500
      ? Object.fromEntries(keys.slice(-500).map((k) => [k, map[k]]))
      : map;
    localStorage.setItem(`falousi.tr.${targetLang}`, JSON.stringify(trimmed));
  } catch {
    // ignore storage quota errors
  }
}

const RUNTIME_CACHE = {
  en: loadLocalCache("en"),
  ar: loadLocalCache("ar"),
};

const PENDING_QUEUE = {
  en: new Set(),
  ar: new Set(),
};

const ATTEMPTED = {
  en: new Set(),
  ar: new Set(),
};

let flushTimer = null;
const subscribers = new Set();

function notifySubscribers() {
  for (const fn of subscribers) {
    fn();
  }
}

function scheduleTranslationFlush() {
  if (flushTimer) return;
  flushTimer = setTimeout(async () => {
    flushTimer = null;
    for (const targetLang of ["en", "ar"]) {
      const batch = Array.from(PENDING_QUEUE[targetLang]).slice(0, 60);
      if (!batch.length) continue;
      for (const item of batch) {
        PENDING_QUEUE[targetLang].delete(item);
        ATTEMPTED[targetLang].add(item);
      }
      if (getDataMode()) {
        continue;
      }
      try {
        const res = await api("translate", {
          method: "POST",
          body: { target: targetLang, texts: batch },
        });
        if (res && res.translations && typeof res.translations === "object") {
          let changed = false;
          for (const [src, translated] of Object.entries(res.translations)) {
            if (translated && typeof translated === "string") {
              RUNTIME_CACHE[targetLang][src] = translated;
              changed = true;
            }
          }
          if (changed) {
            saveLocalCache(targetLang, RUNTIME_CACHE[targetLang]);
            notifySubscribers();
          }
        }
      } catch {
        // Keep original text if offline or unauthenticated
      }
    }
  }, 60);
}

export function translateDynamicText(rawText, targetLang) {
  if (rawText === null || rawText === undefined) return "";
  const text = String(rawText);
  const trimmed = text.trim();
  if (!trimmed) return text;
  // A category path «أكل › قهوة» is translated part by part, so the separator survives.
  if (trimmed.includes(" › ")) {
    return trimmed.split(" › ").map((part) => translateDynamicText(part, targetLang)).join(" › ");
  }

  if (targetLang === "en") {
    if (!ARABIC_CHAR_RE.test(trimmed)) return text;
    if (SEED_AR_TO_EN[trimmed]) return SEED_AR_TO_EN[trimmed];
    if (RUNTIME_CACHE.en[trimmed]) return RUNTIME_CACHE.en[trimmed];
    if (!ATTEMPTED.en.has(trimmed) && ! getDataMode()) {
      PENDING_QUEUE.en.add(trimmed);
      scheduleTranslationFlush();
    }
    return text;
  }

  if (targetLang === "ar") {
    if (ARABIC_CHAR_RE.test(trimmed) || !LATIN_WORD_RE.test(trimmed)) return text;
    const low = trimmed.toLowerCase();
    if (SEED_EN_TO_AR[low]) return SEED_EN_TO_AR[low];
    if (RUNTIME_CACHE.ar[trimmed]) return RUNTIME_CACHE.ar[trimmed];
    if (!ATTEMPTED.ar.has(trimmed) && !getDataMode()) {
      PENDING_QUEUE.ar.add(trimmed);
      scheduleTranslationFlush();
    }
    return text;
  }

  return text;
}

const LanguageContext = createContext({
  lang: "ar",
  t: TEXT.ar,
  tr: (s) => s ?? "",
  setLang: () => {},
  theme: "dark",
  resolvedTheme: "dark",
  setTheme: () => {},
});

function resolveEffectiveTheme(theme) {
  if (theme === "light" || theme === "dark") return theme;
  if (typeof window !== "undefined" && window.matchMedia) {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  return "dark";
}

const LEGACY_INLINE_VARS = [
  "--ground",
  "--surface",
  "--raised",
  "--active",
  "--border",
  "--rule",
  "--control",
  "--ink",
  "--muted",
  "--faint",
  "--primary",
  "--on-primary",
  "--brand",
  "--brand-soft",
  "--brand-ink",
  "--wait",
  "--wait-soft",
  "--stop",
  "--stop-soft",
  "--chart-grid",
  "--chart-compare",
  "--chart-1",
  "--chart-2",
  "--chart-3",
  "--chart-4",
];

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(() => localStorage.getItem("falousi.lang") || "ar");
  const [theme, setThemeState] = useState(() => localStorage.getItem("falousi.theme") || "dark");
  const [resolvedTheme, setResolvedTheme] = useState(() =>
    resolveEffectiveTheme(localStorage.getItem("falousi.theme") || "dark")
  );
  const [trTick, setTrTick] = useState(0);

  useEffect(() => {
    const onUpdate = () => setTrTick((n) => n + 1);
    subscribers.add(onUpdate);
    return () => subscribers.delete(onUpdate);
  }, []);

  useEffect(() => {
    const chosen = lang === "en" ? "en" : "ar";
    document.documentElement.lang = chosen;
    document.documentElement.dir = chosen === "ar" ? "rtl" : "ltr";
    localStorage.setItem("falousi.lang", chosen);
  }, [lang]);

  useEffect(() => {
    localStorage.setItem("falousi.theme", theme);
    localStorage.removeItem("falousi.palette");
    localStorage.removeItem("falousi.paletteCustom");
    for (const v of LEGACY_INLINE_VARS) {
      document.documentElement.style.removeProperty(v);
    }

    const apply = () => {
      const effective = resolveEffectiveTheme(theme);
      setResolvedTheme(effective);
      if (theme === "system") {
        delete document.documentElement.dataset.theme;
      } else {
        document.documentElement.dataset.theme = theme;
      }
    };
    apply();
    if (theme === "system" && window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      const listener = () => apply();
      mq.addEventListener?.("change", listener);
      return () => mq.removeEventListener?.("change", listener);
    }
  }, [theme]);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const tr = useCallback((value) => translateDynamicText(value, lang), [lang, trTick]);

  const t = TEXT[lang] || TEXT.ar;
  return (
    <LanguageContext.Provider
      value={{
        lang,
        t,
        tr,
        setLang: setLangState,
        theme,
        resolvedTheme,
        setTheme: setThemeState,
      }}
    >
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  return useContext(LanguageContext);
}

export const LangProvider = LanguageProvider;
