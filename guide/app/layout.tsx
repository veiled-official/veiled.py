import { DocsLayout } from 'fumadocs-ui/layouts/docs';
import { GeistMono } from 'geist/font/mono';
import { GeistSans } from 'geist/font/sans';
import type { Metadata, Viewport } from 'next';
import type { ReactNode } from 'react';
import Provider from '@/components/Provider';
import { basePath, siteUrl } from '@/lib/site';
import { source } from '@/lib/source';
import { tabs } from '@/lib/tabs';
import './global.css';

const description = 'Learn how to make a Veiled bot with veiled.py.';

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  title: { default: 'veiled.py Guide', template: '%s | veiled.py' },
  description,
  icons: { icon: `${basePath}/icon.png` },
  openGraph: { siteName: 'veiled.py Guide', type: 'website', title: 'veiled.py Guide', description },
};

export const viewport: Viewport = {
  themeColor: [
    { media: '(prefers-color-scheme: light)', color: '#fbfbfb' },
    { media: '(prefers-color-scheme: dark)', color: '#121212' },
  ],
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable} antialiased`} suppressHydrationWarning>
      <body className="flex min-h-screen flex-col overscroll-y-none">
        <Provider>
          <DocsLayout tree={source.getPageTree()} nav={{ title: 'veiled.py Guide' }} tabs={tabs}>
            {children}
          </DocsLayout>
        </Provider>
      </body>
    </html>
  );
}
