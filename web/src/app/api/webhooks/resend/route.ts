import { createClient } from "@supabase/supabase-js";
import { Resend } from "resend";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type ResendEvent = {
  created_at?: string;
  data?: { email_id?: string };
  type?: string;
};

const deliveryStates: Record<string, string> = {
  "email.sent": "accepted",
  "email.delivery_delayed": "accepted",
  "email.delivered": "delivered",
  "email.bounced": "bounced",
  "email.complained": "complained",
  "email.failed": "failed",
  "email.suppressed": "failed",
};

export async function POST(request: Request) {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const serviceRoleKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
  const webhookSecret = process.env.RESEND_WEBHOOK_SECRET;
  if (!supabaseUrl || !serviceRoleKey || !webhookSecret) {
    return Response.json({ error: "Webhook storage is not configured." }, { status: 503 });
  }

  const contentLength = Number(request.headers.get("content-length") ?? "0");
  if (contentLength > 65_536) return new Response("Payload too large", { status: 413 });

  const payload = await request.text();
  if (payload.length > 65_536) return new Response("Payload too large", { status: 413 });

  let event: ResendEvent & { id?: string };
  try {
    const verified = new Resend().webhooks.verify({
      payload,
      headers: {
        id: request.headers.get("svix-id") ?? "",
        timestamp: request.headers.get("svix-timestamp") ?? "",
        signature: request.headers.get("svix-signature") ?? "",
      },
      webhookSecret,
    });
    event = verified as ResendEvent & { id?: string };
  } catch {
    return new Response("Invalid webhook signature", { status: 401 });
  }

  if (!event.id || !event.type) return new Response("Invalid webhook event", { status: 400 });
  const deliveryState = deliveryStates[event.type];
  if (!deliveryState) return Response.json({ received: true, ignored: true });
  const messageId = event.data?.email_id;
  if (!messageId) return new Response("Missing email id", { status: 400 });

  const supabase = createClient(supabaseUrl, serviceRoleKey, {
    auth: { autoRefreshToken: false, persistSession: false },
  });
  const { error } = await supabase.rpc("record_notification_webhook", {
    p_event_id: event.id,
    p_event_type: event.type,
    p_message_id: messageId,
    p_occurred_at: event.created_at ?? null,
    p_delivery_state: deliveryState,
  });
  if (error) return new Response("Webhook could not be stored", { status: 500 });
  return Response.json({ received: true });
}
