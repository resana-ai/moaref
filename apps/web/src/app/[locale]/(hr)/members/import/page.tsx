import { crumbLink } from "@/components/app-link";
import { PageHeader } from "@resana/ui/page-header";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { CsvImport } from "@/components/csv-import";

type Props = { params: Promise<{ locale: string }> };

const TEMPLATE = "نام,موبایل,ایمیل,کد پرسنلی,واحد\nرضا احمدی,09120000005,reza@example.ir,1042,فروش\n";

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "members" });
  return { title: t("importTitle") };
}

export default async function MembersImportPage({ params }: Props) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("members");
  return (
    <>
      <PageHeader
        renderLink={crumbLink}
        breadcrumbs={[{ label: t("title"), href: "/members" }, { label: t("importTitle") }]}
        title={t("importTitle")}
        description={t("importDescription")}
      />
      <CsvImport
        kind="members"
        template={TEMPLATE}
        columns={
          <ul className="ms-5 list-disc space-y-1">
            <li>{t("columns.required")}</li>
            <li>{t("columns.contact")}</li>
            <li>{t("columns.optional")}</li>
            <li>{t("columns.limit")}</li>
          </ul>
        }
      />
    </>
  );
}
