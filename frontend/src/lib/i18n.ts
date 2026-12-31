export type Locale = "en" | "am";

export const dictionaries = {
  en: {
    brand: "AAU Campus Q&A",
    pilotBadge: "IS",
    nav: {
      menu: "Menu",
      questions: "Questions",
      notices: "Notices",
      resources: "Resources",
      deadlines: "Deadlines",
      signIn: "Sign in",
      askQuestion: "Ask a question",
      langToggleLabel: "አማርኛ",
    },
    hero: {
      eyebrow: "SCHOOL OF INFORMATION SCIENCE · ADDIS ABABA UNIVERSITY",
      title: "Trusted answers for every semester.",
      subtitle:
        "One searchable campus hub for course questions, staff-verified procedures, add/drop dates, past exams, and shared student experience, in English and Amharic.",
      primaryCta: "Explore questions",
      secondaryCta: "Sign up with AAU email",
    },
    features: {
      heading: "Built for real campus workflows",
      items: [
        {
          tag: "VERIFIED",
          title: "Staff-Checked Guidance",
          body: "Authorized instructors and department staff verify procedural answers independently from community acceptance, with clear verification and review dates.",
        },
        {
          tag: "BILINGUAL",
          title: "English & Amharic Search",
          body: "Find answers fast across English, Amharic spelling variants, and Latin transliterations, plus real-time similar question suggestions before you post.",
        },
        {
          tag: "REPUTATION",
          title: "Fair Voting & Community Trust",
          body: "Helpful answers rise to the top through peer voting, account-age safeguards, and a transparent daily reputation cap.",
        },
      ],
    },
    footer: {
      description:
        "Official academic Q&A and procedure verification hub for the School of Information Science, Addis Ababa University.",
    },
  },
  am: {
    brand: "AAU የካምፓስ ጥያቄና መልስ",
    pilotBadge: "IS",
    nav: {
      menu: "ምናሌ",
      questions: "ጥያቄዎች",
      notices: "ማስታወቂያዎች",
      resources: "መርጃዎች",
      deadlines: "ቀነ-ገደቦች",
      signIn: "ግባ",
      askQuestion: "ጥያቄ ጠይቅ",
      langToggleLabel: "English",
    },
    hero: {
      eyebrow: "የኢንፎርሜሽን ሳይንስ ትምህርት ቤት · አዲስ አበባ ዩኒቨርሲቲ",
      title: "ለእያንዳንዱ ሴሚስተር የታመኑ መልሶች።",
      subtitle:
        "ለኮርስ ጥያቄዎች፣ በሰራተኞች ለተረጋገጡ አሰራሮች፣ ለአድ/ድሮፕ ቀናት፣ ላለፉ ፈተናዎች እና ለተማሪዎች ልምድ አንድ የጋራ መድረክ፣ በአማርኛ እና በእንግሊዝኛ።",
      primaryCta: "ጥያቄዎችን ይመልከቱ",
      secondaryCta: "በAAU ኢሜይል ይመዝገቡ",
    },
    features: {
      heading: "ለእውነተኛ የካምፓስ ስራዎች የተገነባ",
      items: [
        {
          tag: "የተረጋገጠ",
          title: "በሰራተኞች የተረጋገጠ መመሪያ",
          body: "የተፈቀደላቸው መምህራንና የክፍል ሰራተኞች የአሰራር መልሶችን ያረጋግጣሉ፤ የማረጋገጫና የግምገማ ቀናትም በግልጽ ይታያሉ።",
        },
        {
          tag: "ሁለት ቋንቋ",
          title: "የአማርኛ እና እንግሊዝኛ ፍለጋ",
          body: "የግዕዝ ፊደል ልዩነቶችን፣ በላቲን የተጻፈ አማርኛን እና የፊደል ግድፈቶችን በፍጥነት ይፈልጋል፤ ተመሳሳይ ጥያቄዎችንም ቀድሞ ይጠቁማል።",
        },
        {
          tag: "ዝና",
          title: "ፍትሃዊ ድምጽና የማህበረሰብ እምነት",
          body: "ጠቃሚ መልሶች በፍትሃዊ ድምጽና በግልጽ የቀን የዝና ገደብ አማካኝነት ከላይ ይታያሉ።",
        },
      ],
    },
    footer: {
      description:
        "ለአዲስ አበባ ዩኒቨርሲቲ የኢንፎርሜሽን ሳይንስ ትምህርት ቤት የተዘጋጀ የጥያቄና መልስ እና የአሰራር ማረጋገጫ መድረክ።",
    },
  },
} as const;
