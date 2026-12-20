// Shapes returned by the CamPal API. Money is always integer paise.

export type Source = "demo" | "swiggy";

export interface User {
  id: number;
  name: string;
  email: string;
  avatarUrl: string | null;
  phone: string | null;
  campusId: number | null;
  campusName: string | null;
  foodPreferences: string[];
  isAdmin: boolean;
  isDemo: boolean;
  muteNonEssential: boolean;
}

export interface UserBrief {
  id: number;
  name: string;
  avatarUrl: string | null;
}

export interface PickupLocation {
  id: number;
  name: string;
  description: string | null;
  isActive: boolean;
}

export interface OrderWindow {
  id: number;
  name: string;
  start: string;
  end: string;
  isActive: boolean;
}

export interface Campus {
  id: number;
  name: string;
  slug: string;
  city: string | null;
  latitude: number | null;
  longitude: number | null;
  settings: Record<string, unknown>;
  pickupLocations: PickupLocation[];
  orderWindows: OrderWindow[];
}

export interface Restaurant {
  source: Source;
  id: string;
  name: string;
  imageUrl: string | null;
  cuisines: string[];
  rating: number | null;
  ratingCount: string | null;
  deliveryMinutes: number | null;
  deliveryTimeRange: string | null;
  costForTwo: string | null;
  costForTwoPaise?: number | null;
  area: string | null;
  distanceKm: number | null;
  isVeg: boolean | null;
  offer: string | null;
  availability: string | null;
  nextOpenTime: string | null;
}

export interface Variation {
  id: string;
  name: string;
  price: number;
  inStock: number | boolean | null;
  default: number | boolean | null;
  dependsOn: { groupId: string; variationId: string }[] | null;
}

export interface VariantGroup {
  groupId: string;
  name: string;
  variations: Variation[];
}

export interface AddonGroup {
  groupId: string;
  groupName: string;
  minAddons: number;
  maxAddons: number;
  maxFreeAddons: number | null;
  choices: { id: string; name: string; price: number }[];
}

export interface Customizations {
  format: "variantsV2" | "variations" | null;
  variantsV2: VariantGroup[];
  variations: VariantGroup[];
  addons: AddonGroup[];
}

export interface MenuItem {
  source: Source;
  id: string;
  restaurantId: string;
  restaurantName: string | null;
  name: string;
  description: string | null;
  price: number | null;
  isVeg: boolean | null;
  isBestseller: boolean;
  imageUrl: string | null;
  inStock: boolean;
  rating: number | null;
  hasVariants: boolean;
  hasAddons: boolean;
  priceModel?: string;
  serves?: number | null;
  customizations: Customizations;
  customizationsLoaded: boolean;
}

export interface Selection {
  variants: { groupId: string; variationId: string; name?: string; price?: number }[];
  addons: { groupId: string; choiceId: string; name?: string; price?: number }[];
  format?: string | null;
}

export interface Member extends UserBrief {
  role: "organizer" | "member";
  joinedAt: string;
  subtotal: number;
  itemCount: number;
  selectionsDone: boolean;
}

export interface Invite {
  token: string;
  joinCode: string;
  url: string;
  expiresAt: string;
  problem?: string | null;
  useCount?: number;
}

export type SquadStatus = "open" | "locked" | "ordering" | "ordered" | "completed" | "cancelled";

/** Progress of the squad's demo payment confirmations (amounts in paise). */
export interface PaymentSummary {
  open: boolean;
  billId: number | null;
  total: number;
  paidCount: number;
  pendingCount: number;
  memberCount: number;
  /** every share is fully covered and the covered amounts equal the bill total */
  ready: boolean;
  covered: number;
  collected: number;
  remaining: number;
  pendingNames: string[];
}

export interface Squad {
  id: number;
  name: string;
  group: { id: number | null; name: string; archived: boolean; orderNumber: number; orderCount: number };
  payments: PaymentSummary | null;
  status: SquadStatus;
  isPrivate: boolean;
  campus: { id: number; name: string } | null;
  restaurant: { source: Source; id: string; name: string; imageUrl: string | null };
  organizer: UserBrief;
  pickupLocation: { id: number; name: string } | null;
  locationNote: string | null;
  orderWindow: { id: number; name: string; start: string; end: string } | null;
  joinDeadline: string;
  orderDeadline: string;
  joinDeadlinePassed: boolean;
  orderDeadlinePassed: boolean;
  memberLimit: number | null;
  memberCount: number;
  members: Member[];
  itemCount: number;
  cartTotal: number;
  myRole: "organizer" | "member" | null;
  isMember: boolean;
  lockedAt: string | null;
  swiggyAddressLabel: string | null;
  hasSwiggyAddress: boolean;
  createdAt: string;
  invite?: Invite | null;
  order?: Order | null;
}

export interface CartItem {
  id: number;
  user: UserBrief;
  itemRef: string;
  name: string;
  isVeg: boolean | null;
  unitPrice: number;
  quantity: number;
  subtotal: number;
  customizations: Selection | null;
  note: string | null;
  isMine: boolean;
  shared: {
    roomId: number;
    participants: string[];
    splitMethod: string;
    shares: { userId: number; name: string; avatarUrl: string | null; amount: number | null }[];
  } | null;
  createdAt: string;
}

export interface SquadCart {
  status: SquadStatus;
  editable: boolean;
  items: CartItem[];
  itemTotal: number;
  memberShares: BillMember[];
  snapshot: Record<string, unknown> | null;
}

export interface BillMemberLine {
  key: string;
  name: string;
  amount_paise: number;
  line_total_paise: number;
  shared: boolean;
  split_method: string;
  weight: number;
  weight_total: number;
}

export interface BillMember {
  userId: number;
  name: string;
  items: number;
  charges: number;
  discount: number;
  total: number;
  lines: BillMemberLine[];
}

export interface BillDifference {
  type: string;
  itemRef?: string;
  name?: string;
  message: string;
  [k: string]: unknown;
}

export interface BillSnapshot {
  snapshotId: number | null;
  kind: "estimate" | "actual" | "final";
  source: Source;
  note?: string;
  itemTotal: number;
  charges: { tax: number; packaging: number; delivery: number; platformFee: number; other: number };
  discount: number;
  total: number;
  members: BillMember[];
  lines: { key: string; name: string; amount_paise: number; shared: boolean; split_method: string }[];
  differences: BillDifference[];
  approvedAt?: string | null;
  approvedBy?: number | null;
  createdAt?: string | null;
}

export interface Bill {
  squadStatus: SquadStatus;
  source: Source;
  estimate: BillSnapshot | null;
  approvedEstimate?: BillSnapshot | null;
  actual?: BillSnapshot | null;
  final?: BillSnapshot | null;
  [k: string]: unknown;
}

export interface Participant {
  userId: number;
  name: string;
  avatarUrl: string | null;
  status: "invited" | "joined" | "declined";
  preference: Selection | null;
  preferenceDescription: string | null;
  preferenceNote: string | null;
  confirmed: boolean;
  shareWeight: number | null;
  shareAmount: number | null;
}

export interface SharedRoom {
  id: number;
  status: "open" | "agreed" | "added" | "cancelled";
  confirmedCount: number;
  requiredCount: number;
  confirmationStatus: "awaiting" | "partial" | "everyone_confirmed" | "cancelled";
  sourceCartItemId: number | null;
  item: MenuItem;
  itemName: string;
  quantity: number;
  creator: { id: number; name: string };
  proposal: {
    selection: Selection | null;
    description: string | null;
    unitPrice: number | null;
    total: number | null;
    version: number;
    valid: boolean;
    proposedBy: number | null;
  };
  splitMethod: "equal" | "percentage" | "quantity";
  totalUnits: number | null;
  note: string | null;
  participants: Participant[];
  isParticipant: boolean;
  myStatus: string | null;
  cartItemId: number | null;
  createdAt: string;
}

export interface Settlement {
  userId: number;
  name: string;
  amount: number;
  status: "organizer_self" | "pending" | "marked_paid" | "confirmed";
  note: string | null;
  markedAt: string | null;
  confirmedAt: string | null;
}

export interface Settlements {
  notice: string;
  simulatedOrder: boolean;
  total: number;
  collected: number;
  pending: number;
  isOrganizer: boolean;
  organizer: { id: number; name: string; phone: string | null };
  items: Settlement[];
}

export interface TrackingStage {
  key: string;
  title: string;
  done: boolean;
}

export interface Order {
  id: number;
  squadId: number | null;
  source: Source;
  isSimulated: boolean;
  swiggyOrderId: string | null;
  restaurant: { id: string; name: string };
  status: string;
  statusText: string | null;
  paymentMethod: string | null;
  paymentMethodLabel: string | null;
  paymentStatus: string | null;
  total: number | null;
  items: Record<string, unknown>[] | null;
  pricing: Record<string, unknown> | null;
  addressLabel: string | null;
  payment: {
    bridgeUrl: string | null;
    upiIntentUrl: string | null;
    isQrFlow: boolean | null;
    pollingIntervalInMs: number | null;
    maxTimeToPollForInMs: number | null;
    lastStatus: string | null;
  };
  tracking: {
    simulated?: boolean;
    label?: string;
    stages?: TrackingStage[];
    current?: string;
    currentTitle?: string;
    [k: string]: unknown;
  } | null;
  placedBy: { id: number; name: string };
  createdAt: string;
  updatedAt: string;
}

export interface PaymentOption {
  key: string;
  kind: string;
  label: string;
  enabled: boolean;
  group?: string | null;
  iconUrl?: string | null;
  args: Record<string, unknown>;
}

export interface PaymentOptions {
  options: PaymentOption[];
  otherMethods: { id: string; label: string; group: string }[];
  simulated?: boolean;
  notice?: string;
  paymentAmount?: number | null;
}

export interface ActivityEvent {
  id: number;
  type: string;
  message: string;
  data: Record<string, unknown>;
  createdAt: string;
  actor: { id: number; name: string; avatarUrl?: string | null } | null;
}

export interface Message {
  id: number;
  body: string;
  createdAt: string;
  isMine: boolean;
  user: UserBrief;
}

export interface Notification {
  id: number;
  type: string;
  title: string;
  body: string | null;
  link: string | null;
  isEssential: boolean;
  read: boolean;
  createdAt: string;
  squadId: number | null;
}

export interface SwiggyStatus {
  enabled: boolean;
  environment: string;
  endpoint: string;
  connected: boolean;
  needsReauth: boolean;
  connectedAt: string | null;
  expiresAt: string | null;
  lastError: string | null;
  defaultAddress: { id: string; label: string | null } | null;
  catalogueCheckedAt: string | null;
  catalogueComparison: {
    documented_count: number;
    advertised_count: number;
    documented_not_advertised: string[];
    advertised_not_documented: string[];
    matched: string[];
  } | null;
  orderCapRupees: number;
  auditDate: string;
  tools: { name: string; category: string; mutating: boolean; docUrl: string; purpose: string; advertised: boolean | null }[];
}

export interface SwiggyAddress {
  id: string;
  label?: string | null;
  addressLine?: string | null;
  [k: string]: unknown;
}

export interface PersonalCart {
  source: Source | null;
  restaurant: { id: string; name: string } | null;
  swiggyAddressId: string | null;
  items: { id: number; itemRef: string; name: string; isVeg: boolean | null; unitPrice: number; quantity: number; subtotal: number; customizations: Selection | null }[];
  itemTotal: number;
  estimate?: { simulated: boolean; tax: number; packaging: number; delivery: number; platformFee: number; total: number; note: string };
}

export interface SwiggyCart {
  source: "swiggy";
  cartId: string | null;
  restaurant: { id?: string; name?: string } | null;
  items: { menuItemId: string; name: string; quantity: number; isVeg: boolean | null; inStock: boolean | null; total: number; finalPrice: number }[];
  pricing: { itemTotal: number; deliveryCharge: number; taxesAndCharges: number; packagingFee: number; toPay: number };
  coupon: { code: string | null; discount: number; applied: boolean };
  statusMessage: string | null;
  [k: string]: unknown;
}

/** pending: nothing covered · partial: part covered · paid: fully covered (by the member) ·
 *  on_behalf: fully covered, with at least part paid by other members */
export type ContributionStatus = "pending" | "partial" | "paid" | "on_behalf";

/** One demo share payment simulation or reported live contribution. */
export interface Coverage {
  transactionId: number;
  payerId: number | null;
  payerName: string;
  amount: number;
  kind: "self" | "on_behalf";
  method: string;
  at: string;
}

export interface PaymentTxn {
  id: number;
  amount: number;
  status: "confirmed" | "voided" | "initiated" | "verified" | "rejected" | "expired";
  reference: string | null;
  method: string;
  kind: "self" | "on_behalf";
  payerId: number | null;
  payerName: string;
  createdAt: string;
  resolvedAt: string | null;
}

export interface ContributionRow {
  userId: number;
  name: string;
  avatarUrl: string | null;
  isOrganizer: boolean;
  items: number;
  charges: number;
  discount: number;
  lines: BillMemberLine[];
  ownItems: number;
  sharedItems: number;
  amountDue: number;
  amountPaid: number;
  covered: number;
  balance: number;
  remaining: number;
  refundDue: number;
  status: ContributionStatus;
  coveredBy: Coverage[];
  transactions: PaymentTxn[];
}

export interface SquadPayments {
  squadStatus: SquadStatus;
  method: "demo_ack";
  /** always true: demo payments are simulations; live contributions are reports */
  demo: true;
  source: Source;
  organizer: { id: number; name: string; phone: string | null };
  summary: PaymentSummary;
  total: number | null;
  billId: number | null;
  bill: BillSnapshot | null;
  canConfirm: boolean;
  members: ContributionRow[];
  isOrganizer: boolean;
  viewerId: number;
}

export interface LeaveCheck {
  canLeave: boolean;
  reason: string | null;
  warnings: string[];
  newOrganizer: string | null;
  cancelsSquad: boolean;
  unlocksCart: boolean;
  outstanding: number;
}

export interface DeleteCheck {
  canDelete: boolean;
  reason: string | null;
  name: string;
  warnings: string[];
  memberCount: number;
}

export interface SquadHistory {
  group: { id: number | null; name: string };
  orders: {
    id: number;
    orderNumber: number | null;
    restaurant: { name: string; imageUrl: string | null; source: Source };
    status: SquadStatus;
    createdAt: string;
    total: number | null;
    itemCount: number;
    orderId: number | null;
    isCurrent: boolean;
  }[];
}
