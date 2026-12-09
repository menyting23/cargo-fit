import type { Core } from '@strapi/strapi';
import fs from 'node:fs';
import path from 'node:path';

const TRUCK = 'api::truck.truck';
const ITEM = 'api::item.item';
const CUSTOMER = 'api::customer.customer';

const DASHBOARD_TOKEN_NAME = 'dashboard (read-only)';
const DASHBOARD_PERMISSIONS = [TRUCK, ITEM, CUSTOMER].flatMap((uid) => [`${uid}.find`, `${uid}.findOne`]);

type MockItem = { ref: string; name?: string; length: number; width: number; height: number; orientation?: unknown };
type MockData = {
  trucks: { ref: string; name?: string; length: number; width: number; height: number }[];
  customers: { ref: string; name?: string; items: MockItem[] }[];
};

/** Create or update a document identified by its unique `ref`. Returns the documentId. */
async function upsertByRef(strapi: Core.Strapi, uid: any, data: Record<string, unknown>): Promise<string> {
  const docs = strapi.documents(uid);
  const existing = await docs.findFirst({ filters: { ref: data.ref } } as any);
  if (existing) {
    await docs.update({ documentId: existing.documentId, data } as any);
    return existing.documentId;
  }
  const created = await docs.create({ data } as any);
  return created.documentId;
}

/** Load fictional demo data (data/mock-data.json). Safe to run repeatedly. */
async function seedMockData(strapi: Core.Strapi) {
  const file = path.join(process.cwd(), 'data', 'mock-data.json');
  const mock: MockData = JSON.parse(fs.readFileSync(file, 'utf8'));

  for (const truck of mock.trucks) await upsertByRef(strapi, TRUCK, truck);

  for (const customer of mock.customers) {
    const itemIds: string[] = [];
    for (const item of customer.items) itemIds.push(await upsertByRef(strapi, ITEM, item));
    await upsertByRef(strapi, CUSTOMER, { ref: customer.ref, name: customer.name, items: itemIds });
  }

  strapi.log.info(
    `[cargo-fit] mock data seeded: ${mock.trucks.length} trucks, ${mock.customers.length} customers`
  );
}

/**
 * Make sure a read-only API token exists whose secret equals DASHBOARD_API_TOKEN, so the dashboard
 * can be configured from .env without clicking through the admin panel.
 */
async function ensureDashboardToken(strapi: Core.Strapi, secret: string) {
  const tokens = strapi.service('admin::api-token') as any;
  const encryption = strapi.service('admin::encryption') as any;

  let token = await strapi.db.query('admin::api-token').findOne({ where: { name: DASHBOARD_TOKEN_NAME } });
  if (!token) {
    token = await tokens.create({
      name: DASHBOARD_TOKEN_NAME,
      description: 'Used by the cargo-fit dashboard. Managed from DASHBOARD_API_TOKEN in .env.',
      type: 'custom',
      kind: 'content-api',
      lifespan: null,
      permissions: DASHBOARD_PERMISSIONS,
    });
  }

  await strapi.db.query('admin::api-token').update({
    where: { id: token.id },
    data: { accessKey: tokens.hash(secret), encryptedKey: encryption.encrypt(secret) },
  });
  strapi.log.info(`[cargo-fit] API token "${DASHBOARD_TOKEN_NAME}" is in sync with DASHBOARD_API_TOKEN`);
}

export default {
  register(/* { strapi }: { strapi: Core.Strapi } */) {},

  async bootstrap({ strapi }: { strapi: Core.Strapi }) {
    if (process.env.SEED_MOCK_DATA === 'true') {
      try {
        await seedMockData(strapi);
      } catch (err) {
        strapi.log.error(`[cargo-fit] mock data seeding failed: ${(err as Error).message}`);
      }
    }

    const secret = process.env.DASHBOARD_API_TOKEN;
    if (secret) {
      try {
        await ensureDashboardToken(strapi, secret);
      } catch (err) {
        strapi.log.error(`[cargo-fit] could not provision dashboard API token: ${(err as Error).message}`);
      }
    }
  },
};
