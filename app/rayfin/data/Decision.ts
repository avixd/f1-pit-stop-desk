import { date, decimal, entity, role, text, uuid } from "@microsoft/rayfin-core";

/**
 * One decision a user made, with the evidence as it looked at that moment.
 *
 * The figures are copied in, not looked up later. The model changes when data is reloaded, and a
 * decision must be judged on what the person could see when they made it.
 */
@entity()
// Each person sees and changes only their own decisions. The database enforces this, not the screen.
@role("authenticated", "*", { policy: (claims, item) => claims.sub.eq(item.user_id) })
export class Decision {
    @uuid() id!: string;
    @text({ max: 80 }) race!: string;
    @text({ max: 120 }) question!: string;
    @text({ max: 40 }) callShown!: string;
    @text({ max: 40 }) choice!: string;
    @text({ max: 500 }) reason!: string;
    // Four decimals. The default keeps two, and wear is shown with three.
    @decimal({ precision: 9, scale: 4 }) pitLoss!: number;
    @decimal({ precision: 9, scale: 4 }) wear!: number;
    @date() createdAt!: Date;
    @text() user_id!: string;
}
