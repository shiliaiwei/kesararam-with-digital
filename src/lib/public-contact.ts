// This address is public on the website. Configure it in the deployment environment.
const configuredEmail = process.env.NEXT_PUBLIC_CONTACT_EMAIL?.trim();
export const contactEmail = configuredEmail && /^[^\s@?#]+@[^\s@?#]+\.[^\s@?#]+$/.test(configuredEmail)
  ? configuredEmail
  : undefined;
export const contactHref = contactEmail ? `mailto:${contactEmail}` : "https://t.me/kesararamwithdigital";
export const contactLabel = contactEmail ?? "Telegram";
export const contactText = contactEmail ?? "Telegram @kesararamwithdigital";
