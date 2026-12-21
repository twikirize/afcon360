import type { RequestOptions } from "../api/client";

export type NativeEventSummary = {
  public_id: string;
  slug: string;
  name: string;
  description: string;
  category: string;
  city: string;
  country: string;
  venue: string | null;
  start_date: string | null;
  end_date: string | null;
  timezone_name: string | null;
  image_url: string | null;
  currency: string;
  featured: boolean;
  registration_required: boolean;
  registration_fee: string;
  website: string | null;
};

export type NativeEventTicketType = {
  ticket_token: string;
  name: string;
  description: string;
  price: string;
  currency: string;
  capacity_limited: boolean;
  remaining: number | null;
  available_from: string | null;
  available_until: string | null;
  is_available_now: boolean;
};

export type NativeEventDetail = NativeEventSummary & {
  ticket_availability: NativeEventTicketType[];
  registration: {
    state: string;
    message: string;
    opens_at: string | null;
    closes_at: string | null;
    remaining_capacity: number | null;
  };
};

export type NativeEventList = {
  items: NativeEventSummary[];
  limit: number;
  offset: number;
  has_more: boolean;
};

export type NativeEventRegistration = {
  registration_reference: string;
  ticket_number: string;
  purchase_reference?: string | null;
  is_booker?: boolean;
  event_phase?: "upcoming" | "in_progress" | "past" | "cancelled" | "unavailable" | "undated" | "unknown";
  event: {
    public_id: string | null;
    name: string | null;
    city: string | null;
    country: string | null;
    start_date: string | null;
    end_date: string | null;
    timezone_name?: string | null;
    image_url?: string | null;
  };
  ticket_type: string;
  attendee_name: string;
  status: string;
  payment_status: string;
  amount: string;
  currency: string;
  created_at: string | null;
  can_cancel?: boolean;
  cancellation_message?: string | null;
  refund_status?: string;
};

export type NativeEventAttendeeInput = {
  name: string;
  email: string;
  phone?: string;
  nationality?: string;
  id_type?: "passport" | "national_id" | "drivers_license";
  id_number?: string;
};

export type NativeEventGroupRegistration = {
  group_booking_id: string;
  registrations: NativeEventRegistration[];
  booker_registered: boolean;
  already_processed: boolean;
};

export type NativeEventAccessPass = {
  registration_reference: string;
  ticket_number: string;
  event_name: string;
  event_date: string | null;
  timezone_name: string | null;
  status: "valid";
  qr_code: string;
};

export type NativeEventCancellation = {
  registration_reference: string;
  status: "cancelled";
  refund_status: "not_applicable" | "pending" | "completed" | "failed" | "not_started";
  message: string;
};

export type NativeEventPaidPurchase = {
  purchase_reference: string;
  wallet_invoice_id: string;
  event_public_id: string;
  event_name: string;
  amount: string;
  currency: string;
  payment_status: string;
  booker_already_registered: boolean;
  status: "pending_payment";
  payment_owner: "wallet";
  wallet_invoice_endpoint: string;
  wallet_methods_endpoint: string;
  wallet_pay_endpoint: string;
  events_confirmation_endpoint: string;
  checkout_url: string;
  registrations: Array<{
    registration_reference: string;
    ticket_number: string;
    attendee_name: string;
    is_booker?: boolean;
    status: string;
    payment_status: string;
  }>;
  already_processed: boolean;
  message: string;
};

export type NativeEventPaidPurchaseConfirmation = {
  purchase_reference: string;
  status: "confirmed";
  already_processed: boolean;
  registrations: Array<{
    registration_reference: string;
    ticket_number: string;
    attendee_name: string;
    status: string;
    payment_status: string;
  }>;
};

export type NativeEventRegistrationList = {
  items: NativeEventRegistration[];
  limit: number;
  offset: number;
  has_more: boolean;
};

type Envelope<T> = {
  success: boolean;
  code?: string;
  message?: string;
  data?: T;
};

export type NativeEventRequestClient = {
  request<T>(path: string, options?: RequestOptions): Promise<T>;
};

export class MobileEventClient {
  constructor(private readonly api: NativeEventRequestClient) {}

  private async unwrap<T>(path: string, options?: RequestOptions): Promise<T> {
    const response = await this.api.request<Envelope<T>>(path, options);
    if (!response.success || response.data === undefined) {
      const error = new Error(response.message ?? "AFCON360 could not complete the event request.");
      Object.assign(error, { code: response.code });
      throw error;
    }
    return response.data;
  }

  listEvents(input: { query?: string; city?: string; country?: string; category?: string; limit?: number; offset?: number } = {}): Promise<NativeEventList> {
    const params = new URLSearchParams();
    if (input.query) params.set("q", input.query);
    if (input.city) params.set("city", input.city);
    if (input.country) params.set("country", input.country);
    if (input.category) params.set("category", input.category);
    params.set("limit", String(input.limit ?? 20));
    params.set("offset", String(input.offset ?? 0));
    return this.unwrap<NativeEventList>(`/api/mobile/v1/events?${params.toString()}`);
  }

  getEvent(publicId: string): Promise<NativeEventDetail> {
    return this.unwrap<NativeEventDetail>(
      `/api/mobile/v1/events/${encodeURIComponent(publicId)}`
    );
  }

  registerFreeTicket(
    eventPublicId: string,
    ticketToken: string,
    group?: {
      attendees: NativeEventAttendeeInput[];
      groupBookingId: string;
      groupLabel?: string;
      includeBooker?: boolean;
    }
  ): Promise<NativeEventRegistration | NativeEventGroupRegistration> {
    return this.unwrap<NativeEventRegistration | NativeEventGroupRegistration>(
      `/api/mobile/v1/events/${encodeURIComponent(eventPublicId)}/registrations`,
      {
        method: "POST",
        body: {
          ticket_token: ticketToken,
          ...(group
            ? {
                group_attendees: group.attendees,
                group_booking_id: group.groupBookingId,
                group_label: group.groupLabel,
                include_booker: group.includeBooker,
              }
            : {}),
        },
      }
    );
  }

  createPaidTicketPurchase(
    eventPublicId: string,
    ticketToken: string,
    idempotencyKey: string,
    input: {
      attendees?: NativeEventAttendeeInput[];
      includeBooker?: boolean;
    } = {}
  ): Promise<NativeEventPaidPurchase> {
    return this.unwrap<NativeEventPaidPurchase>(
      `/api/mobile/v1/events/${encodeURIComponent(eventPublicId)}/purchase`,
      {
        method: "POST",
        body: {
          ticket_token: ticketToken,
          idempotency_key: idempotencyKey,
          attendees: input.attendees ?? [],
          include_booker: input.includeBooker ?? true,
        },
      }
    );
  }

  confirmPaidTicketPurchase(
    purchaseReference: string,
    walletInvoiceId: string
  ): Promise<NativeEventPaidPurchaseConfirmation> {
    return this.unwrap<NativeEventPaidPurchaseConfirmation>(
      `/api/mobile/v1/events/purchases/${encodeURIComponent(purchaseReference)}/confirm`,
      {
        method: "POST",
        body: { wallet_invoice_id: walletInvoiceId },
      }
    );
  }

  getPaidTicketPurchase(
    purchaseReference: string
  ): Promise<NativeEventPaidPurchase> {
    return this.unwrap<NativeEventPaidPurchase>(
      `/api/mobile/v1/events/purchases/${encodeURIComponent(purchaseReference)}`
    );
  }

  listRegistrations(limit = 20, offset = 0): Promise<NativeEventRegistrationList> {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    return this.unwrap<NativeEventRegistrationList>(`/api/mobile/v1/events/registrations?${params.toString()}`);
  }

  getRegistration(reference: string): Promise<NativeEventRegistration> {
    return this.unwrap<NativeEventRegistration>(
      `/api/mobile/v1/events/registrations/${encodeURIComponent(reference)}`
    );
  }

  getAccessPass(reference: string): Promise<NativeEventAccessPass> {
    return this.unwrap<NativeEventAccessPass>(
      `/api/mobile/v1/events/registrations/${encodeURIComponent(reference)}/access-pass`
    );
  }

  cancelRegistration(reference: string): Promise<NativeEventCancellation> {
    return this.unwrap<NativeEventCancellation>(
      `/api/mobile/v1/events/registrations/${encodeURIComponent(reference)}/cancel`,
      { method: "POST", body: {} }
    );
  }


}
